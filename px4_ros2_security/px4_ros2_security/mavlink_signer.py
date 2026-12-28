"""Byte-accurate MAVLink v2 native 13-byte message signing & anti-replay verifier.

Implements the official MAVLink v2 Message Signing (Authentication) 13-byte trailer format
paired with compact prototype bridge payloads (16 B NED waypoint, 8 B 1 Hz confirmation):
  Note: This is a custom safety-bridge control protocol using standard MAVLink v2 framing
  and signing; it is not claiming direct byte-level interoperability with PX4's native
  53-byte SET_POSITION_TARGET_LOCAL_NED wire payload.
  Frame layout:
    [0]      0xFD (MAVLink v2 magic)
    [1]      payload length (0..255)
    [2]      incompat_flags (bit 0 = 0x01 indicates MAVLINK_IFLAG_SIGNED)
    [3]      compat_flags (0x00)
    [4]      seq (0..255)
    [5]      sysid
    [6]      compid
    [7..9]   msgid (24-bit little-endian)
    [10..10+len-1]  payload
    [10+len..10+len+1]  CRC-16/MCRF4XX (header[1:] + payload + CRC_EXTRA)
    [optional 13 B signature trailer if incompat_flags & 0x01]:
      link_id (1 B) | timestamp_10us (6 B little-endian) | sha256_trunc (6 B)

  Signature formula:
    SHA-256(secret_key_32B || frame[0 : 10+len+2] || link_id[1B] || timestamp_10us[6B])[:6]
"""

from __future__ import annotations

import hashlib
import hmac
import math
import struct
import time
from dataclasses import dataclass
from typing import Optional

MAVLINK_V2_MAGIC = 0xFD
MAVLINK_IFLAG_SIGNED = 0x01
SIGNATURE_LEN = 13

# Message IDs used in the prototype control bridge
MSG_ID_HEARTBEAT = 0
MSG_ID_SET_POSITION_TARGET_LOCAL_NED = 84
MSG_ID_AUTH_HEARTBEAT = 39001

# CRC_EXTRA constants (standard MAVLink values for 0 & 84; fixed constant for 39001)
CRC_EXTRA_MAP = {
    MSG_ID_HEARTBEAT: 50,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED: 143,
    MSG_ID_AUTH_HEARTBEAT: 77,
}

# Exact required payload lengths for whitelisted bridge messages
EXACT_PAYLOAD_LEN_MAP = {
    MSG_ID_AUTH_HEARTBEAT: 8,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED: 16,
}
# Backward-compatible alias
MIN_PAYLOAD_LEN_MAP = EXACT_PAYLOAD_LEN_MAP

# Physical corridor bounds for local NED waypoints (prototype workshop bounds)
MAX_WAYPOINT_XY_M = 500.0
MIN_WAYPOINT_Z_NED_M = -50.0
MAX_WAYPOINT_Z_NED_M = 0.0

# MAVLink timestamp epoch: 2015-01-01T00:00:00Z, units = 10 microseconds
MAVLINK_EPOCH_UNIX = 1420070400.0


def crc16_mcrf4xx(data: bytes, crc_extra: int) -> int:
    """Compute MAVLink X.25 / MCRF4XX CRC-16 including CRC_EXTRA byte."""
    crc = 0xFFFF
    for byte in data:
        tmp = byte ^ (crc & 0xFF)
        tmp ^= (tmp << 4) & 0xFF
        crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF
    tmp = crc_extra ^ (crc & 0xFF)
    tmp ^= (tmp << 4) & 0xFF
    crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF
    return crc


def current_mavlink_timestamp_10us(now_unix: Optional[float] = None) -> int:
    """Return current 48-bit MAVLink signing timestamp in 10-microsecond ticks."""
    t = time.time() if now_unix is None else now_unix
    ticks = int(max(0.0, (t - MAVLINK_EPOCH_UNIX) * 1e5))
    return ticks & ((1 << 48) - 1)


@dataclass(frozen=True)
class ParsedMavlinkFrame:
    seq: int
    sysid: int
    compid: int
    msgid: int
    payload: bytes
    signed: bool
    link_id: Optional[int] = None
    timestamp_10us: Optional[int] = None


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    reason: str
    frame: Optional[ParsedMavlinkFrame] = None


def encode_waypoint_payload(x_ned: float, y_ned: float, z_ned: float, max_speed_mps: float = 3.0) -> bytes:
    """Compact 16-byte waypoint payload carried by MSG_ID_SET_POSITION_TARGET_LOCAL_NED (84).

    Note: The 4th float (max_speed_mps) is a reserved protocol field; SafetyStateMachine
    enforces state-machine speed caps (3.0 / 1.5 m/s) rather than trusting external speed limits.
    """
    return struct.pack("<ffff", float(x_ned), float(y_ned), float(z_ned), float(max_speed_mps))


def decode_waypoint_payload(payload: bytes) -> tuple[float, float, float, float]:
    if len(payload) != 16:
        raise ValueError(f"Waypoint payload must be exactly 16 bytes, got {len(payload)}")
    vals = struct.unpack("<ffff", payload)
    if not all(math.isfinite(v) for v in vals):
        raise ValueError(f"Non-finite float in waypoint payload: {vals}")
    return vals


def encode_auth_heartbeat_payload(hb_seq: int, link_status: int = 1) -> bytes:
    """8-byte signed 1 Hz confirmation payload carried by MSG_ID_AUTH_HEARTBEAT (39001)."""
    return struct.pack("<II", int(hb_seq), int(link_status))


def decode_auth_heartbeat_payload(payload: bytes) -> tuple[int, int]:
    if len(payload) != 8:
        raise ValueError(f"Heartbeat payload must be exactly 8 bytes, got {len(payload)}")
    return struct.unpack("<II", payload)


class MavlinkV2Signer:
    """Produces MAVLink v2 frames with official 13-byte SHA-256 signature trailer."""

    def __init__(self, secret_key: bytes, link_id: int = 1, sysid: int = 255, compid: int = 190):
        if len(secret_key) != 32:
            raise ValueError("MAVLink v2 secret_key must be exactly 32 bytes")
        self.secret_key = secret_key
        self.link_id = link_id & 0xFF
        self.sysid = sysid & 0xFF
        self.compid = compid & 0xFF
        self._seq = 0
        self._last_ts = 0

    def next_timestamp(self, now_unix: Optional[float] = None) -> int:
        ts = current_mavlink_timestamp_10us(now_unix)
        if ts <= self._last_ts:
            ts = self._last_ts + 1
        self._last_ts = ts
        return ts

    def build_frame(
        self,
        msgid: int,
        payload: bytes,
        signed: bool = True,
        timestamp_10us: Optional[int] = None,
        override_key: Optional[bytes] = None,
        override_link_id: Optional[int] = None,
    ) -> bytes:
        if msgid not in CRC_EXTRA_MAP:
            raise ValueError(f"Unsupported msgid {msgid}")
        if len(payload) > 255:
            raise ValueError("Payload exceeds 255 bytes")

        incompat = MAVLINK_IFLAG_SIGNED if signed else 0x00
        seq = self._seq & 0xFF
        self._seq = (self._seq + 1) & 0xFF

        header = struct.pack(
            "<BBBBBBB",
            MAVLINK_V2_MAGIC,
            len(payload),
            incompat,
            0x00,
            seq,
            self.sysid,
            self.compid,
        ) + struct.pack("<I", msgid)[:3]

        crc = crc16_mcrf4xx(header[1:] + payload, CRC_EXTRA_MAP[msgid])
        core = header + payload + struct.pack("<H", crc)
        if not signed:
            return core

        lid = self.link_id if override_link_id is None else (override_link_id & 0xFF)
        ts = self.next_timestamp() if timestamp_10us is None else (timestamp_10us & ((1 << 48) - 1))
        ts_bytes = ts.to_bytes(6, byteorder="little", signed=False)
        key = self.secret_key if override_key is None else override_key
        sig_input = key + core + bytes([lid]) + ts_bytes
        sig6 = hashlib.sha256(sig_input).digest()[:6]
        return core + bytes([lid]) + ts_bytes + sig6


class MavlinkV2Verifier:
    """Verifies MAVLink v2 CRC, 13-byte signature, link_id/sysid whitelist, and monotonic timestamps."""

    def __init__(
        self,
        secret_key: bytes,
        trusted_link_id: int = 1,
        trusted_sysid: int = 255,
        allowed_msgids: Optional[set[int]] = None,
        min_timestamp_10us: int = 0,
    ):
        if len(secret_key) != 32:
            raise ValueError("MAVLink v2 secret_key must be exactly 32 bytes")
        self.secret_key = secret_key
        self.trusted_link_id = trusted_link_id & 0xFF
        self.trusted_sysid = trusted_sysid & 0xFF
        self.allowed_msgids = allowed_msgids or {
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            MSG_ID_AUTH_HEARTBEAT,
        }
        # Optional boot-time timestamp floor to bound replay window across bridge restarts
        self.min_timestamp_10us = max(0, int(min_timestamp_10us))
        # Monotonic timestamp state keyed by (link_id, sysid, compid)
        self._last_ts_by_stream: dict[tuple[int, int, int], int] = {}

    def verify(self, raw: bytes) -> VerifyResult:
        if len(raw) < 12 or raw[0] != MAVLINK_V2_MAGIC:
            return VerifyResult(False, "MALFORMED_HEADER")

        plen = raw[1]
        incompat = raw[2]
        seq = raw[4]
        sysid = raw[5]
        compid = raw[6]
        msgid = struct.unpack("<I", raw[7:10] + b"\x00")[0]

        if msgid not in CRC_EXTRA_MAP:
            return VerifyResult(False, "UNKNOWN_MSGID")
        if msgid not in self.allowed_msgids:
            return VerifyResult(False, "MSGID_NOT_WHITELISTED")

        expected_plen = EXACT_PAYLOAD_LEN_MAP.get(msgid)
        if expected_plen is not None and plen != expected_plen:
            return VerifyResult(False, "BAD_PAYLOAD_LEN")

        signed = bool(incompat & MAVLINK_IFLAG_SIGNED)
        expected_len = 10 + plen + 2 + (SIGNATURE_LEN if signed else 0)
        if len(raw) != expected_len:
            return VerifyResult(False, "LENGTH_MISMATCH")

        core = raw[: 10 + plen + 2]
        payload = raw[10 : 10 + plen]
        rx_crc = struct.unpack("<H", raw[10 + plen : 10 + plen + 2])[0]
        calc_crc = crc16_mcrf4xx(raw[1 : 10 + plen], CRC_EXTRA_MAP[msgid])
        if rx_crc != calc_crc:
            return VerifyResult(False, "BAD_CRC")

        if not signed:
            return VerifyResult(False, "UNSIGNED_FRAME")

        if sysid != self.trusted_sysid:
            return VerifyResult(False, "UNTRUSTED_SYSID")

        trailer = raw[10 + plen + 2 :]
        link_id = trailer[0]
        ts_bytes = trailer[1:7]
        rx_sig6 = trailer[7:13]
        ts_10us = int.from_bytes(ts_bytes, byteorder="little", signed=False)

        if link_id != self.trusted_link_id:
            return VerifyResult(False, "BAD_LINK_ID")

        expected_sig6 = hashlib.sha256(self.secret_key + core + bytes([link_id]) + ts_bytes).digest()[:6]
        if not hmac.compare_digest(rx_sig6, expected_sig6):
            return VerifyResult(False, "BAD_SIGNATURE")

        if self.min_timestamp_10us > 0 and ts_10us <= self.min_timestamp_10us:
            return VerifyResult(False, "REPLAY_OR_STALE_TIMESTAMP")

        stream_key = (link_id, sysid, compid)
        last_ts = self._last_ts_by_stream.get(stream_key)
        if last_ts is not None and ts_10us <= last_ts:
            return VerifyResult(False, "REPLAY_OR_STALE_TIMESTAMP")

        # Semantic payload validation before committing monotonic timestamp state
        if msgid == MSG_ID_SET_POSITION_TARGET_LOCAL_NED:
            vals = struct.unpack("<ffff", payload)
            x_ned, y_ned, z_ned, _ = vals
            if (
                not all(math.isfinite(v) for v in vals)
                or abs(x_ned) > MAX_WAYPOINT_XY_M
                or abs(y_ned) > MAX_WAYPOINT_XY_M
                or z_ned < MIN_WAYPOINT_Z_NED_M
                or z_ned > MAX_WAYPOINT_Z_NED_M
            ):
                return VerifyResult(False, "BAD_PAYLOAD_VALUE")
        elif msgid == MSG_ID_AUTH_HEARTBEAT:
            _, link_status = struct.unpack("<II", payload)
            if link_status not in (0, 1, 2):
                return VerifyResult(False, "BAD_PAYLOAD_VALUE")

        self._last_ts_by_stream[stream_key] = ts_10us
        parsed = ParsedMavlinkFrame(
            seq=seq,
            sysid=sysid,
            compid=compid,
            msgid=msgid,
            payload=payload,
            signed=True,
            link_id=link_id,
            timestamp_10us=ts_10us,
        )
        return VerifyResult(True, "OK", parsed)
