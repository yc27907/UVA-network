#!/usr/bin/env python3
"""Deterministic real-OS-UDP verification suite for Subsystem 2 (control & safety).

Sends serialized MAVLink v2 binary frames (0xFD + 13 B native signature trailer) over real
AF_INET/SOCK_DGRAM loopback sockets (127.0.0.1:0), verifies them byte-by-byte using
MavlinkV2Verifier, and steps the exact SafetyStateMachine + 20 Hz first-order kinematic
plant used by demo_console/live_runtime.py (explicitly disclosed as NOT PX4 SITL).

Hardening guarantees:
  - Uses explicit runtime check ledger (never Python `assert`, safe under `python3 -O`).
  - Checks exact per-tick UDP arrival counts (no silent spillover across ticks).
  - Builds Case 3 rejection chart dynamically from actual recorded packet events.
  - Stages all outputs in a temp dir and publishes atomically ONLY when all checks pass.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import os
import select
import shutil
import socket
import sys
import tempfile
import time
from typing import Any, Optional

DEMO_ROOT = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(DEMO_ROOT, ".."))
PX4_PKG_ROOT = os.path.join(REPO_ROOT, "px4_ros2_security")
if PX4_PKG_ROOT not in sys.path:
    sys.path.insert(0, PX4_PKG_ROOT)

from px4_ros2_security.mavlink_signer import (
    MSG_ID_AUTH_HEARTBEAT,
    MSG_ID_HEARTBEAT,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
    MavlinkV2Signer,
    MavlinkV2Verifier,
    current_mavlink_timestamp_10us,
    decode_auth_heartbeat_payload,
    decode_waypoint_payload,
    encode_auth_heartbeat_payload,
    encode_waypoint_payload,
)
from px4_ros2_security.safety_logic import SafetyConfig, SafetyState, SafetyStateMachine

SECRET_KEY = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff")
WRONG_KEY = bytes.fromhex("ffeeddccbbaa99887766554433221100ffeeddccbbaa99887766554433221100")

CSV_HEADER = [
    "t_s", "state", "latched", "speed_limit_mps", "horiz_speed_mps",
    "pos_x", "pos_y", "pos_z", "tgt_x", "tgt_y", "tgt_z",
    "reject_total", "request_land",
]

DT = 0.05  # 20 Hz model logic step (discrete simulation time, not wall-clock sleep)


def record_check(
    checks: list[dict[str, Any]],
    name: str,
    ok: bool,
    expected: str,
    actual: Any,
) -> None:
    checks.append(
        {
            "name": name,
            "ok": bool(ok),
            "expected": expected,
            "actual": actual,
        }
    )


class UdpLoopbackHarness:
    """Real OS UDP loopback pair + SafetyStateMachine + first-order kinematic plant."""

    def __init__(self, min_timestamp_10us: int = 0) -> None:
        self.rx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx_sock.bind(("127.0.0.1", 0))
        self.rx_sock.setblocking(False)
        self.port = int(self.rx_sock.getsockname()[1])

        self.tx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.target = ("127.0.0.1", self.port)

        self.cfg = SafetyConfig()
        self.sm = SafetyStateMachine(self.cfg, home_ned=(0.0, 0.0, 0.0))
        self.signer = MavlinkV2Signer(SECRET_KEY, link_id=1, sysid=255, compid=190)
        self.verifier = MavlinkV2Verifier(
            SECRET_KEY,
            trusted_link_id=1,
            trusted_sysid=255,
            min_timestamp_10us=min_timestamp_10us,
        )

        self.pos = [0.0, 0.0, -2.5]
        self.vel = [0.0, 0.0, 0.0]
        self.armed = True
        self.landed = False
        self.prev_state = self.sm.state

        self.udp_sent = 0
        self.udp_received = 0
        self.tick_mismatch_count = 0
        self.ok_count = 0
        self.reject_by_reason: dict[str, int] = {}
        self.packet_events: list[dict[str, Any]] = []
        self.transitions: list[dict[str, Any]] = []
        self.rows: list[list[Any]] = []
        self.trace: list[dict[str, Any]] = []

    def close(self) -> None:
        self.rx_sock.close()
        self.tx_sock.close()

    def send(self, raw: bytes) -> None:
        self.tx_sock.sendto(raw, self.target)
        self.udp_sent += 1

    def drain_udp(self, now_s: float, expected_new: int = 0) -> int:
        received_now = 0
        deadline = time.monotonic() + 0.05
        while True:
            timeout = 0.004 if received_now < expected_new else 0.0
            ready, _, _ = select.select([self.rx_sock], [], [], timeout)
            if not ready:
                if received_now >= expected_new or time.monotonic() >= deadline:
                    break
                continue
            while True:
                try:
                    raw, _ = self.rx_sock.recvfrom(2048)
                except BlockingIOError:
                    break
                self.udp_received += 1
                received_now += 1
                self._process_frame(now_s, raw)
            if received_now >= expected_new:
                continue
        if received_now != expected_new:
            self.tick_mismatch_count += 1
        return received_now

    def _process_frame(self, now_s: float, raw: bytes) -> None:
        res = self.verifier.verify(raw)
        msgid = int.from_bytes(raw[7:10], "little") if len(raw) >= 10 and raw[0] == 0xFD else None
        if not res.ok or res.frame is None:
            self.reject_by_reason[res.reason] = self.reject_by_reason.get(res.reason, 0) + 1
            self.sm.on_signature_reject(now_s, res.reason)
            self.packet_events.append(
                {
                    "t_s": round(now_s, 3),
                    "msgid": msgid,
                    "bytes": len(raw),
                    "ok": False,
                    "reason": res.reason,
                }
            )
            return

        self.ok_count += 1
        frame = res.frame
        if frame.msgid == MSG_ID_AUTH_HEARTBEAT:
            hb_seq, link_status = decode_auth_heartbeat_payload(frame.payload)
            accepted = self.sm.on_auth_heartbeat(now_s)
            if link_status == 2:
                self.sm.on_route_switch(now_s)
                note = "ROUTE_SWITCH"
            elif link_status == 0:
                self.sm.on_dual_link_down(now_s)
                note = "DUAL_LINK_DOWN"
            else:
                note = "OK" if accepted else "IGNORED_LATCHED"
            self.packet_events.append(
                {
                    "t_s": round(now_s, 3),
                    "msgid": frame.msgid,
                    "hb_seq": hb_seq,
                    "bytes": len(raw),
                    "ok": accepted,
                    "reason": note,
                }
            )
        elif frame.msgid == MSG_ID_SET_POSITION_TARGET_LOCAL_NED:
            x, y, z, _ = decode_waypoint_payload(frame.payload)
            accepted = self.sm.on_verified_waypoint(now_s, x, y, z)
            self.packet_events.append(
                {
                    "t_s": round(now_s, 3),
                    "msgid": frame.msgid,
                    "wp_ned": [x, y, z],
                    "bytes": len(raw),
                    "ok": accepted,
                    "reason": "OK" if accepted else f"IGNORED_{self.sm.state.value}",
                }
            )

    def step_plant(self, now_s: float) -> dict[str, Any]:
        pre_x = self.pos[0]
        out = self.sm.step(now_s, DT, tuple(self.pos), tuple(self.vel))
        if out.state != self.prev_state:
            self.transitions.append(
                {
                    "t_s": round(now_s, 2),
                    "from": self.prev_state.value,
                    "to": out.state.value,
                    "reason": self.sm.last_transition_reason,
                }
            )
            self.prev_state = out.state

        if self.landed:
            self.vel = [0.0, 0.0, 0.0]
            self.pos[2] = 0.0
        elif out.request_land:
            # Idealized vertical descent once arrival tolerance (<=0.5 m & <=0.3 m/s) is met
            self.vel[0] = 0.0
            self.vel[1] = 0.0
            self.vel[2] = 0.85 if self.pos[2] < -0.02 else 0.0
            self.pos[2] = min(0.0, self.pos[2] + self.vel[2] * DT)
            if self.pos[2] >= -0.02:
                self.pos[2] = 0.0
                self.vel = [0.0, 0.0, 0.0]
                self.landed = True
                self.armed = False
        else:
            alpha = 0.25
            for i in range(3):
                self.vel[i] += alpha * (out.command_vel_ned[i] - self.vel[i])
                self.pos[i] += self.vel[i] * DT

        horiz_v = math.hypot(self.vel[0], self.vel[1])
        hb_age = self.sm.heartbeat_age_s(now_s)
        sample = {
            "t_s": round(now_s, 3),
            "state": out.state.value,
            "latched": out.latched,
            "v_lim": out.speed_limit_mps,
            "v": horiz_v,
            "pre_x": pre_x,
            "x": self.pos[0],
            "y": self.pos[1],
            "z": self.pos[2],
            "tx": out.target_ned[0],
            "ty": out.target_ned[1],
            "tz": out.target_ned[2],
            "reject_total": self.sm.total_reject_count,
            "active_rejects": self.sm.active_rejects_in_window(now_s),
            "hb_age_s": hb_age if hb_age is not None else 0.0,
            "request_land": out.request_land,
        }
        self.trace.append(sample)
        self.rows.append(
            [
                f"{now_s:.3f}", out.state.value, int(out.latched),
                f"{out.speed_limit_mps:.2f}", f"{horiz_v:.3f}",
                f"{self.pos[0]:.3f}", f"{self.pos[1]:.3f}", f"{self.pos[2]:.3f}",
                f"{out.target_ned[0]:.3f}", f"{out.target_ned[1]:.3f}", f"{out.target_ned[2]:.3f}",
                self.sm.total_reject_count, int(out.request_land),
            ]
        )
        return sample

    def write_csv(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(CSV_HEADER)
            w.writerows(self.rows)


def send_hb(h: UdpLoopbackHarness, seq: int, status: int = 1) -> None:
    h.send(
        h.signer.build_frame(
            MSG_ID_AUTH_HEARTBEAT,
            encode_auth_heartbeat_payload(seq, link_status=status),
            signed=True,
        )
    )


def send_wp(
    h: UdpLoopbackHarness,
    x: float,
    y: float,
    z: float = -2.5,
    signed: bool = True,
    override_key: Optional[bytes] = None,
    override_link_id: Optional[int] = None,
) -> bytes:
    frame = h.signer.build_frame(
        MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
        encode_waypoint_payload(x, y, z),
        signed=signed,
        override_key=override_key,
        override_link_id=override_link_id,
    )
    h.send(frame)
    return frame


def run_baseline_clean(stage_dir: str) -> dict[str, Any]:
    h = UdpLoopbackHarness()
    checks: list[dict[str, Any]] = []
    try:
        hb_seq = 1
        for tick in range(int(18.0 / DT) + 1):
            t = round(tick * DT, 6)
            sent = 0
            if tick % 20 == 0 and t <= 17.0:
                send_hb(h, hb_seq)
                hb_seq += 1
                sent += 1
            if tick == 20:
                send_wp(h, 30.0, 0.0, -2.5)
                sent += 1
            h.drain_udp(t, expected_new=sent)
            h.step_plant(t)

        h.write_csv(os.path.join(stage_dir, "Baseline_Clean_UDP.csv"))
        max_v = max(s["v"] for s in h.trace)
        final_err = math.hypot(h.pos[0] - 30.0, h.pos[1] - 0.0)
        record_check(checks, "no_state_transitions", len(h.transitions) == 0, "0", len(h.transitions))
        record_check(checks, "zero_rejects", h.sm.total_reject_count == 0, "0", h.sm.total_reject_count)
        record_check(checks, "max_speed_within_cap", max_v <= 3.001, "<= 3.001 m/s", round(max_v, 4))
        record_check(checks, "arrival_error", final_err <= 0.5, "<= 0.5 m", round(final_err, 4))
        record_check(
            checks,
            "per_tick_udp_exact",
            h.udp_sent == h.udp_received and h.tick_mismatch_count == 0,
            f"rx==tx & mismatches==0",
            f"rx={h.udp_received}, tx={h.udp_sent}, mismatches={h.tick_mismatch_count}",
        )
        passed = all(c["ok"] for c in checks)
        return {
            "scenario": "Baseline_Clean_UDP",
            "duration_s": 18.0,
            "udp_sent": h.udp_sent,
            "udp_received": h.udp_received,
            "ok_packets": h.ok_count,
            "reject_total": h.sm.total_reject_count,
            "reject_by_reason": h.reject_by_reason,
            "accepted_waypoints": h.sm.total_accepted_waypoints,
            "transitions": h.transitions,
            "max_horiz_speed_mps": round(max_v, 3),
            "final_pos_ned": [round(v, 3) for v in h.pos],
            "target_error_m": round(final_err, 3),
            "csv": "Baseline_Clean_UDP.csv",
            "checks": checks,
            "pass": passed,
        }
    finally:
        h.close()


def run_case3(
    stage_dir: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    h = UdpLoopbackHarness()
    checks: list[dict[str, Any]] = []
    wp_matrix_events: list[dict[str, Any]] = []
    try:
        hb_seq = 1
        saved_valid_wp = b""
        for tick in range(int(14.0 / DT) + 1):
            t = round(tick * DT, 6)
            sent = 0
            if tick % 20 == 0 and t <= 13.0:
                send_hb(h, hb_seq)
                hb_seq += 1
                sent += 1
            evt_label = None
            if tick == 20:
                saved_valid_wp = send_wp(h, 18.0, 0.0, -2.5)
                sent += 1
                evt_label = "合法航点\n(18,0)"
            elif tick == 60:
                send_wp(h, 99.0, 99.0, -2.5, signed=False)
                sent += 1
                evt_label = "未签名帧\n(99,99)"
            elif tick == 120:
                send_wp(h, 88.0, -88.0, -2.5, signed=True, override_key=WRONG_KEY)
                sent += 1
                evt_label = "错钥签名\n(88,-88)"
            elif tick == 180:
                h.send(saved_valid_wp)
                sent += 1
                evt_label = "原样重放\n旧合法帧"
            h.drain_udp(t, expected_new=sent)
            if evt_label is not None and h.packet_events:
                last_ev = h.packet_events[-1]
                wp_matrix_events.append(
                    {
                        "label": evt_label,
                        "bytes": last_ev["bytes"],
                        "ok": bool(last_ev["ok"]),
                        "reason": last_ev["reason"],
                    }
                )
            h.step_plant(t)

        h.write_csv(os.path.join(stage_dir, "Case3_SpoofAndReplay_UDP.csv"))
        final_err = math.hypot(h.pos[0] - 18.0, h.pos[1] - 0.0)
        expected_rej = {
            "UNSIGNED_FRAME": 1,
            "BAD_SIGNATURE": 1,
            "REPLAY_OR_STALE_TIMESTAMP": 1,
        }
        record_check(checks, "three_canonical_rejects", h.reject_by_reason == expected_rej, str(expected_rej), dict(h.reject_by_reason))
        record_check(checks, "remains_normal", len(h.transitions) == 0, "0 transitions", len(h.transitions))
        record_check(checks, "target_unchanged", h.sm.active_target_ned == (18.0, 0.0, -2.5), "(18.0, 0.0, -2.5)", list(h.sm.active_target_ned))
        record_check(checks, "arrival_error", final_err <= 0.5, "<= 0.5 m", round(final_err, 4))
        record_check(
            checks,
            "per_tick_udp_exact",
            h.udp_sent == h.udp_received and h.tick_mismatch_count == 0,
            "rx==tx & mismatches==0",
            f"rx={h.udp_received}, tx={h.udp_sent}, mismatches={h.tick_mismatch_count}",
        )
        passed = all(c["ok"] for c in checks)
        summary = {
            "scenario": "Case3_SpoofAndReplay_UDP",
            "duration_s": 14.0,
            "udp_sent": h.udp_sent,
            "udp_received": h.udp_received,
            "ok_packets": h.ok_count,
            "reject_total": h.sm.total_reject_count,
            "reject_by_reason": h.reject_by_reason,
            "accepted_waypoints": h.sm.total_accepted_waypoints,
            "transitions": h.transitions,
            "max_horiz_speed_mps": round(max(s["v"] for s in h.trace), 3),
            "final_pos_ned": [round(v, 3) for v in h.pos],
            "active_target_ned": list(h.sm.active_target_ned),
            "target_error_m": round(final_err, 3),
            "csv": "Case3_SpoofAndReplay_UDP.csv",
            "checks": checks,
            "pass": passed,
        }
        trace_copy = list(h.trace)
    finally:
        h.close()

    # Extended protocol boundary checks over real UDP (including NaN float & boot floor)
    boot_floor = current_mavlink_timestamp_10us() + 1000
    hx = UdpLoopbackHarness(min_timestamp_10us=boot_floor)
    ext_checks: list[dict[str, Any]] = []
    try:
        ext_cases = [
            (
                "错误 link_id",
                "BAD_LINK_ID",
                hx.signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(42.0, 0.0, -2.5),
                    signed=True,
                    timestamp_10us=boot_floor + 10,
                    override_link_id=2,
                ),
            ),
            (
                "过短载荷\n(4 B)",
                "BAD_PAYLOAD_LEN",
                hx.signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    b"\x01\x02\x03\x04",
                    signed=True,
                    timestamp_10us=boot_floor + 20,
                ),
            ),
            (
                "已签普通心跳\n(msgid=0)",
                "MSGID_NOT_WHITELISTED",
                hx.signer.build_frame(
                    MSG_ID_HEARTBEAT,
                    b"\x00" * 9,
                    signed=True,
                    timestamp_10us=boot_floor + 30,
                ),
            ),
            (
                "非法 sysid\n(99)",
                "UNTRUSTED_SYSID",
                MavlinkV2Signer(SECRET_KEY, link_id=1, sysid=99, compid=190).build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(42.0, 0.0, -2.5),
                    signed=True,
                    timestamp_10us=boot_floor + 40,
                ),
            ),
            (
                "启动前旧戳\n重放",
                "REPLAY_OR_STALE_TIMESTAMP",
                hx.signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(42.0, 0.0, -2.5),
                    signed=True,
                    timestamp_10us=boot_floor - 50,
                ),
            ),
            (
                "非有限坐标\n(NaN)",
                "BAD_PAYLOAD_VALUE",
                hx.signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(float("nan"), 0.0, -2.5),
                    signed=True,
                    timestamp_10us=boot_floor + 50,
                ),
            ),
        ]
        results_list: list[dict[str, Any]] = []
        for idx, (display_label, expected_reason, frame) in enumerate(ext_cases):
            hx.send(frame)
            hx.drain_udp(round(idx * 0.1, 3), expected_new=1)
            got = hx.packet_events[-1]
            matched = (not got["ok"]) and (got["reason"] == expected_reason)
            record_check(ext_checks, f"ext_{expected_reason}", matched, f"ok=False, reason={expected_reason}", f"ok={got['ok']}, reason={got['reason']}")
            results_list.append(
                {
                    "display_label": display_label,
                    "label": expected_reason,
                    "bytes": got["bytes"],
                    "ok": bool(got["ok"]),
                    "reason": got["reason"],
                    "check_pass": matched,
                }
            )
        record_check(
            ext_checks,
            "ext_per_tick_udp_exact",
            hx.udp_sent == hx.udp_received and hx.tick_mismatch_count == 0,
            "rx==tx & mismatches==0",
            f"rx={hx.udp_received}, tx={hx.udp_sent}, mismatches={hx.tick_mismatch_count}",
        )
        ext_summary = {
            "scenario": "Case3_ExtendedChecks_UDP",
            "udp_sent": hx.udp_sent,
            "udp_received": hx.udp_received,
            "boot_floor_10us": boot_floor,
            "checks": results_list,
            "assertions": ext_checks,
            "pass": all(c["ok"] for c in ext_checks),
        }
    finally:
        hx.close()

    return summary, trace_copy, wp_matrix_events, ext_summary


def run_case4(stage_dir: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    h = UdpLoopbackHarness()
    checks: list[dict[str, Any]] = []
    try:
        hb_seq = 1
        ignored_wp_ok = False
        for tick in range(int(22.0 / DT) + 1):
            t = round(tick * DT, 6)
            sent = 0
            if tick % 20 == 0 and t <= 21.0:
                send_hb(h, hb_seq)
                hb_seq += 1
                sent += 1
            if tick == 20:
                send_wp(h, 50.0, 0.0, -2.5)
                sent += 1
            elif tick in (100, 110, 120):
                send_wp(h, 60.0 + tick, 8.0, -2.5, signed=True, override_key=WRONG_KEY)
                sent += 1
            elif tick == 160:
                send_wp(h, 80.0, 0.0, -2.5)
                sent += 1
            h.drain_udp(t, expected_new=sent)
            h.step_plant(t)
            if tick == 160 and h.packet_events:
                last_evt = h.packet_events[-1]
                ignored_wp_ok = (last_evt["reason"] == "IGNORED_ALERT") and (
                    h.sm.active_target_ned == (50.0, 0.0, -2.5)
                )

        h.write_csv(os.path.join(stage_dir, "Case4_AlertSpeedLimit_UDP.csv"))
        alert_entry = next((tr for tr in h.transitions if tr["to"] == "ALERT"), None)
        recovery_entry = next((tr for tr in h.transitions if tr["from"] == "ALERT" and tr["to"] == "NORMAL"), None)
        settled_alert_max_v = max(s["v"] for s in h.trace if 7.8 <= s["t_s"] <= 10.95)
        post_recovery_max_v = max(s["v"] for s in h.trace if s["t_s"] >= 13.0)

        record_check(checks, "alert_entry_6s", alert_entry is not None and abs(alert_entry["t_s"] - 6.0) <= 0.05, "6.00 s", alert_entry["t_s"] if alert_entry else None)
        record_check(checks, "recovery_11_05s", recovery_entry is not None and abs(recovery_entry["t_s"] - 11.05) <= 0.06, "11.05 s", recovery_entry["t_s"] if recovery_entry else None)
        record_check(checks, "ignored_wp_at_8s", ignored_wp_ok, "True", ignored_wp_ok)
        record_check(checks, "settled_alert_speed", settled_alert_max_v <= 1.501, "<= 1.501 m/s (t>=7.8s)", round(settled_alert_max_v, 4))
        record_check(checks, "post_recovery_reaccel", post_recovery_max_v > 2.50, "> 2.50 m/s", round(post_recovery_max_v, 4))
        record_check(
            checks,
            "per_tick_udp_exact",
            h.udp_sent == h.udp_received and h.tick_mismatch_count == 0,
            "rx==tx & mismatches==0",
            f"rx={h.udp_received}, tx={h.udp_sent}, mismatches={h.tick_mismatch_count}",
        )
        passed = all(c["ok"] for c in checks)
        summary = {
            "scenario": "Case4_AlertSpeedLimit_UDP",
            "duration_s": 22.0,
            "udp_sent": h.udp_sent,
            "udp_received": h.udp_received,
            "ok_packets": h.ok_count,
            "reject_total": h.sm.total_reject_count,
            "reject_by_reason": h.reject_by_reason,
            "transitions": h.transitions,
            "alert_entry_s": alert_entry["t_s"] if alert_entry else None,
            "recovery_s": recovery_entry["t_s"] if recovery_entry else None,
            "ignored_wp_at_8s": ignored_wp_ok,
            "settled_alert_max_speed_mps": round(settled_alert_max_v, 3),
            "post_recovery_max_speed_mps": round(post_recovery_max_v, 3),
            "final_pos_ned": [round(v, 3) for v in h.pos],
            "csv": "Case4_AlertSpeedLimit_UDP.csv",
            "checks": checks,
            "pass": passed,
        }
        return summary, list(h.trace)
    finally:
        h.close()


def run_case4b(stage_dir: str) -> dict[str, Any]:
    h = UdpLoopbackHarness()
    checks: list[dict[str, Any]] = []
    try:
        hb_seq = 1
        for tick in range(int(15.0 / DT) + 1):
            t = round(tick * DT, 6)
            sent = 0
            if tick % 20 == 0 and t <= 14.0:
                status = 2 if tick == 100 else 1
                send_hb(h, hb_seq, status=status)
                hb_seq += 1
                sent += 1
            if tick == 20:
                send_wp(h, 40.0, 0.0, -2.5)
                sent += 1
            h.drain_udp(t, expected_new=sent)
            h.step_plant(t)

        h.write_csv(os.path.join(stage_dir, "Case4b_RouteSwitchAlert_UDP.csv"))
        alert_entry = next((tr for tr in h.transitions if tr["to"] == "ALERT"), None)
        recovery_entry = next((tr for tr in h.transitions if tr["from"] == "ALERT" and tr["to"] == "NORMAL"), None)
        settled_alert_max_v = max(s["v"] for s in h.trace if 6.8 <= s["t_s"] <= 9.95)
        record_check(checks, "alert_entry_5s", alert_entry is not None and abs(alert_entry["t_s"] - 5.0) <= 0.05, "5.00 s", alert_entry["t_s"] if alert_entry else None)
        record_check(checks, "recovery_10s", recovery_entry is not None and abs(recovery_entry["t_s"] - 10.0) <= 0.05, "10.00 s", recovery_entry["t_s"] if recovery_entry else None)
        record_check(checks, "settled_alert_speed", settled_alert_max_v <= 1.501, "<= 1.501 m/s (t>=6.8s)", round(settled_alert_max_v, 4))
        record_check(
            checks,
            "per_tick_udp_exact",
            h.udp_sent == h.udp_received and h.tick_mismatch_count == 0,
            "rx==tx & mismatches==0",
            f"rx={h.udp_received}, tx={h.udp_sent}, mismatches={h.tick_mismatch_count}",
        )
        passed = all(c["ok"] for c in checks)
        return {
            "scenario": "Case4b_RouteSwitchAlert_UDP",
            "duration_s": 15.0,
            "udp_sent": h.udp_sent,
            "udp_received": h.udp_received,
            "ok_packets": h.ok_count,
            "reject_total": h.sm.total_reject_count,
            "transitions": h.transitions,
            "alert_entry_s": alert_entry["t_s"] if alert_entry else None,
            "recovery_s": recovery_entry["t_s"] if recovery_entry else None,
            "settled_alert_max_speed_mps": round(settled_alert_max_v, 3),
            "final_pos_ned": [round(v, 3) for v in h.pos],
            "csv": "Case4b_RouteSwitchAlert_UDP.csv",
            "checks": checks,
            "pass": passed,
        }
    finally:
        h.close()


def run_case5(stage_dir: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    h = UdpLoopbackHarness()
    checks: list[dict[str, Any]] = []
    try:
        hb_seq = 1
        midflight_reset_blocked = False
        resumed_hb_ignored = False
        late_wp_ignored = False
        pre_latch_x = 0.0
        for tick in range(int(32.0 / DT) + 1):
            t = round(tick * DT, 6)
            sent = 0
            if tick % 20 == 0 and (t <= 5.0 or t >= 13.0) and t <= 31.0:
                send_hb(h, hb_seq)
                hb_seq += 1
                sent += 1
            if tick == 20:
                send_wp(h, 25.0, 0.0, -2.5)
                sent += 1
            elif tick == 280:
                send_wp(h, 50.0, 0.0, -2.5)
                sent += 1
            h.drain_udp(t, expected_new=sent)
            if tick == 260 and h.packet_events:
                resumed_hb_ignored = h.packet_events[-1]["reason"] == "IGNORED_LATCHED"
            if tick == 280 and h.packet_events:
                late_wp_ignored = h.packet_events[-1]["reason"] == "IGNORED_ISOLATED_RETURN"
            if tick == 300:
                midflight_reset_blocked = not h.sm.reset_after_disarm(landed=h.landed, armed=h.armed)
            sample = h.step_plant(t)
            if tick == 200:
                # Record exact position BEFORE the first return integration step
                pre_latch_x = sample["pre_x"]

        h.write_csv(os.path.join(stage_dir, "Case5_IsolatedReturnLatch_UDP.csv"))
        latch_entry = next((tr for tr in h.transitions if tr["to"] == "ISOLATED_RETURN"), None)
        return_samples = [
            s for s in h.trace if s["state"] == "ISOLATED_RETURN" and not s["request_land"]
        ]
        max_alt_dev = max((abs((-s["z"]) - 2.5) for s in return_samples), default=99.0)
        land_start_s = next((s["t_s"] for s in h.trace if s["request_land"]), None)
        touchdown_s = next((s["t_s"] for s in h.trace if s["z"] == 0.0), None)
        final_xy_err = math.hypot(h.pos[0], h.pos[1])
        post_disarm_reset_ok = h.sm.reset_after_disarm(landed=h.landed, armed=h.armed)

        record_check(checks, "latch_at_10s", latch_entry is not None and abs(latch_entry["t_s"] - 10.0) <= 0.05, "10.00 s", latch_entry["t_s"] if latch_entry else None)
        record_check(checks, "latch_in_agv_corridor", pre_latch_x > 18.0, "> 18.0 m", round(pre_latch_x, 4))
        record_check(checks, "resumed_hb_ignored", resumed_hb_ignored, "True", resumed_hb_ignored)
        record_check(checks, "late_wp_ignored", late_wp_ignored, "True", late_wp_ignored)
        record_check(checks, "midflight_reset_blocked", midflight_reset_blocked, "True", midflight_reset_blocked)
        record_check(checks, "constant_return_altitude", max_alt_dev < 0.01, "< 0.01 m", round(max_alt_dev, 4))
        record_check(checks, "landed_and_disarmed", h.landed and not h.armed, "landed=True & armed=False", f"landed={h.landed}, armed={h.armed}")
        record_check(checks, "final_xy_error", final_xy_err <= 0.5, "<= 0.5 m", round(final_xy_err, 4))
        record_check(checks, "post_disarm_reset_allowed", post_disarm_reset_ok, "True", post_disarm_reset_ok)
        record_check(
            checks,
            "per_tick_udp_exact",
            h.udp_sent == h.udp_received and h.tick_mismatch_count == 0,
            "rx==tx & mismatches==0",
            f"rx={h.udp_received}, tx={h.udp_sent}, mismatches={h.tick_mismatch_count}",
        )
        passed = all(c["ok"] for c in checks)
        summary = {
            "scenario": "Case5_IsolatedReturnLatch_UDP",
            "duration_s": 32.0,
            "udp_sent": h.udp_sent,
            "udp_received": h.udp_received,
            "ok_packets": h.ok_count,
            "reject_total": h.sm.total_reject_count,
            "transitions": h.transitions,
            "latch_entry_s": latch_entry["t_s"] if latch_entry else None,
            "pre_latch_pos_x_m": round(pre_latch_x, 3),
            "latch_pos_x_m": round(pre_latch_x, 3),
            "max_return_alt_dev_m": round(max_alt_dev, 4),
            "land_trigger_s": round(land_start_s, 2) if land_start_s is not None else None,
            "touchdown_s": round(touchdown_s, 2) if touchdown_s is not None else None,
            "resumed_hb_ignored_at_13s": resumed_hb_ignored,
            "late_wp_ignored_at_14s": late_wp_ignored,
            "midflight_reset_blocked_at_15s": midflight_reset_blocked,
            "post_disarm_reset_allowed": post_disarm_reset_ok,
            "final_pos_ned": [round(v, 3) for v in h.pos],
            "final_xy_error_m": round(final_xy_err, 3),
            "landed": h.landed,
            "armed": h.armed,
            "csv": "Case5_IsolatedReturnLatch_UDP.csv",
            "checks": checks,
            "pass": passed,
        }
        return summary, list(h.trace)
    finally:
        h.close()


def render_figures(
    stage_dir: str,
    case3_trace: list[dict[str, Any]],
    case3_wp_events: list[dict[str, Any]],
    case3_ext: dict[str, Any],
    case4_trace: list[dict[str, Any]],
    case5_trace: list[dict[str, Any]],
) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["Heiti SC", "Arial Unicode MS", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    navy = "#17365D"
    teal = "#0F766E"
    brick = "#A63226"
    slate = "#475569"
    grid_c = "#CBD5E1"

    saved: list[str] = []

    # Figure 1: Dynamically built from actual captured Case 3 + Extended UDP packet events
    matrix_rows: list[tuple[str, bool, str]] = []
    for ev in case3_wp_events:
        txt = f"放行并执行 ({ev['bytes']} B)" if ev["ok"] else f"拒收: {ev['reason']} ({ev['bytes']} B)"
        matrix_rows.append((ev["label"], bool(ev["ok"]), txt))
    for ev in case3_ext["checks"]:
        txt = f"放行 ({ev['bytes']} B)" if ev["ok"] else f"拒收: {ev['reason']} ({ev['bytes']} B)"
        matrix_rows.append((ev["display_label"], bool(ev["ok"]), txt))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 4.1), dpi=300, gridspec_kw={"width_ratios": [1.14, 1.0]})
    labels = [r[0] for r in matrix_rows]
    y_pos = list(range(len(labels)))[::-1]
    colors = [teal if r[1] else brick for r in matrix_rows]
    ax1.barh(y_pos, [1.0] * len(labels), color=colors, height=0.60, alpha=0.9)
    for y, (_, _, txt) in zip(y_pos, matrix_rows):
        ax1.text(0.03, y, txt, va="center", ha="left", fontsize=6.7, color="#FFFFFF", fontweight="bold")
    ax1.set_yticks(y_pos, labels, fontsize=7.2)
    ax1.set_xlim(0, 1.02)
    ax1.set_xticks([])
    ax1.set_title("用例 3 报文验签与边界拒收结果 (真实 UDP)", fontsize=9.2, pad=8)
    for sp in ("top", "right", "bottom"):
        ax1.spines[sp].set_visible(False)

    ts3 = [s["t_s"] for s in case3_trace]
    tx3 = [s["tx"] for s in case3_trace]
    px3 = [s["x"] for s in case3_trace]
    ax2.plot(ts3, tx3, linestyle="--", color=slate, linewidth=1.4, label="当前有效目标 X (m)")
    ax2.plot(ts3, px3, color=navy, linewidth=1.9, label="实际北向位置 X (m)")
    for t_inj, lbl in [(3.0, "t=3s\n未签名"), (6.0, "t=6s\n错签"), (9.0, "t=9s\n重放")]:
        ax2.axvline(t_inj, color=brick, linestyle=":", linewidth=1.0)
        ax2.text(t_inj + 0.12, 3.0, lbl, fontsize=6.8, color=brick, va="bottom")
    ax2.set_ylim(-0.5, 22.0)
    ax2.set_xlim(0, 14.0)
    ax2.set_xlabel("模型逻辑时间 (s)", fontsize=8.5)
    ax2.set_ylabel("走廊北向位置 X (m)", fontsize=8.5)
    ax2.set_title("注入三类攻击期间目标航点保持 18.0 m", fontsize=9.2, pad=8)
    ax2.grid(True, linestyle="--", color=grid_c, alpha=0.6)
    ax2.legend(loc="center right", fontsize=7.5, frameon=True, facecolor="#FFFFFF")
    plt.tight_layout()
    p1 = os.path.join(stage_dir, "ctrl_case3_interception.png")
    fig.savefig(p1)
    plt.close(fig)
    saved.append(p1)

    # Figure 2: Case 4 ALERT speed cap & 5 s sliding reject window
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.8, 5.2), dpi=300, sharex=True, gridspec_kw={"height_ratios": [1.45, 1.0]})
    ts4 = [s["t_s"] for s in case4_trace]
    vlim4 = [s["v_lim"] for s in case4_trace]
    vact4 = [s["v"] for s in case4_trace]
    rej4 = [s["active_rejects"] for s in case4_trace]

    ax1.axvspan(6.0, 11.05, color="#FDE68A", alpha=0.28, label="ALERT 警戒限速区 (上限 1.5 m/s)")
    ax1.plot(ts4, vlim4, linestyle="--", color=slate, linewidth=1.4, label="状态机速度上限 (m/s)")
    ax1.plot(ts4, vact4, color=navy, linewidth=1.9, label="实际水平速度 (m/s)")
    for t_m, txt, col, yo in [
        (6.0, "进入 ALERT\nt=6.00 s", brick, 3.38),
        (8.0, "忽略合法航点\nt=8.00 s", slate, 2.38),
        (11.05, "恢复 NORMAL\nt=11.05 s", teal, 3.38),
    ]:
        ax1.axvline(t_m, color=col, linestyle="-.", linewidth=1.0)
        ax1.text(t_m + 0.16, yo, txt, fontsize=7.0, color=col, va="center")
    ax1.set_ylim(-0.1, 3.85)
    ax1.set_ylabel("水平速度 (m/s)", fontsize=8.5)
    ax1.set_title("用例 4：5 s 内连续 3 次错签触发 ALERT 限速与净空恢复 (真实 UDP)", fontsize=9.8, pad=8)
    ax1.grid(True, linestyle="--", color=grid_c, alpha=0.6)
    ax1.legend(loc="lower right", fontsize=7.5, frameon=True, facecolor="#FFFFFF")

    ax2.step(ts4, rej4, where="post", color=brick, linewidth=1.7, label="5 s 滑窗内拒收次数")
    ax2.axhline(3, color="#111827", linestyle="--", linewidth=1.1, label="警戒阈值 (3 次)")
    for t_i in (5.0, 5.5, 6.0):
        ax2.axvline(t_i, color=brick, linestyle=":", linewidth=0.8)
    ax2.set_ylim(-0.2, 3.8)
    ax2.set_xlim(0, 22.0)
    ax2.set_yticks([0, 1, 2, 3])
    ax2.set_xlabel("模型逻辑时间 (s)", fontsize=8.5)
    ax2.set_ylabel("拒收计数", fontsize=8.5)
    ax2.grid(True, linestyle="--", color=grid_c, alpha=0.6)
    ax2.legend(loc="upper right", fontsize=7.5, frameon=True, facecolor="#FFFFFF")
    plt.tight_layout()
    p2 = os.path.join(stage_dir, "ctrl_case4_alert_speed.png")
    fig.savefig(p2)
    plt.close(fig)
    saved.append(p2)

    # Figure 3: Case 5 5.0 s timeout latch, constant-altitude return, and landing at (0,0)
    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(8.8, 6.8), dpi=300, sharex=True)
    ts5 = [s["t_s"] for s in case5_trace]
    px5 = [s["x"] for s in case5_trace]
    alt5 = [-s["z"] for s in case5_trace]
    hba5 = [s["hb_age_s"] for s in case5_trace]
    land_t = next(s["t_s"] for s in case5_trace if s["request_land"])
    td_t = next(s["t_s"] for s in case5_trace if s["z"] == 0.0)

    ax1.axhspan(5.0, 25.5, color="#E2E8F0", alpha=0.55, label="AGV 运行禁盲降区 (5~25 m)")
    ax1.plot(ts5, px5, color=navy, linewidth=1.9, label="走廊北向位置 X (m)")
    ax1.set_ylim(-1.2, 29.5)
    ax1.set_ylabel("位置 X (m)", fontsize=8.5)
    ax1.set_title("用例 5：签名确认中断 5.0 s 锁存定高折返起点 (真实 UDP，一阶运动学模型)", fontsize=9.8, pad=8)
    ax1.grid(True, linestyle="--", color=grid_c, alpha=0.6)
    ax1.legend(loc="upper right", fontsize=7.5, frameon=True, facecolor="#FFFFFF")

    ax2.plot(ts5, alt5, color=teal, linewidth=1.9, label="飞行高度 -Z (m)")
    ax2.axhline(2.5, color=slate, linestyle="--", linewidth=1.0, label="巡航高度 2.50 m")
    ax2.set_ylim(-0.2, 3.15)
    ax2.set_ylabel("高度 (m)", fontsize=8.5)
    ax2.grid(True, linestyle="--", color=grid_c, alpha=0.6)
    ax2.legend(loc="lower left", fontsize=7.5, frameon=True, facecolor="#FFFFFF")

    ax3.plot(ts5, hba5, color=brick, linewidth=1.7, label="距上次有效签名确认时间 (s)")
    ax3.axhline(5.0, color="#111827", linestyle="--", linewidth=1.1, label="锁存阈值 (5.0 s)")
    ax3.text(14.0, 23.5, "锁存后忽略恢复确认帧，计时持续累加", fontsize=7.0, color=brick)
    ax3.set_ylim(-0.8, 29.0)
    ax3.set_xlim(0, 32.0)
    ax3.set_xlabel("模型逻辑时间 (s)", fontsize=8.5)
    ax3.set_ylabel("确认超时计时 (s)", fontsize=8.5)
    ax3.grid(True, linestyle="--", color=grid_c, alpha=0.6)
    ax3.legend(loc="upper left", fontsize=7.5, frameon=True, facecolor="#FFFFFF")

    markers = [
        (5.0, "停发确认\nt=5.0 s", slate, 28.8),
        (10.0, "锁存返航\nt=10.0 s", brick, 28.8),
        (13.0, "恢复确认\n(不解锁)", slate, 28.8),
        (14.0, "合法航点\n(被忽略)", slate, 21.5),
        (land_t, f"到达(0,0)\nt={land_t:.1f}s", teal, 28.8),
        (td_t, f"着陆上锁\nt={td_t:.1f}s", navy, 28.8),
    ]
    for ax in (ax1, ax2, ax3):
        for tm, _, col, _ in markers:
            ax.axvline(tm, color=col, linestyle="-.", linewidth=0.8, alpha=0.85)
    for tm, txt, col, y_lbl in markers:
        ax1.text(tm + 0.15, y_lbl, txt, fontsize=6.2, color=col, va="top")

    plt.tight_layout()
    p3 = os.path.join(stage_dir, "ctrl_case5_isolated_return.png")
    fig.savefig(p3)
    plt.close(fig)
    saved.append(p3)

    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic real-UDP control verification suite")
    parser.add_argument(
        "--out-dir",
        default=os.path.join(DEMO_ROOT, "results"),
        help="Directory for CSVs, JSON summary, and plots",
    )
    parser.add_argument("--no-plots", action="store_true")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    batch_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with tempfile.TemporaryDirectory(dir=args.out_dir, prefix=".stage_") as stage_dir:
        baseline = run_baseline_clean(stage_dir)
        case3, case3_trace, case3_wp_events, case3_ext = run_case3(stage_dir)
        case4, case4_trace = run_case4(stage_dir)
        case4b = run_case4b(stage_dir)
        case5, case5_trace = run_case5(stage_dir)

        scenarios = [baseline, case3, case4, case4b, case5]
        all_passed = all(sc["pass"] for sc in scenarios) and bool(case3_ext["pass"])

        figures: list[str] = []
        if not args.no_plots:
            try:
                figures = [
                    os.path.basename(p)
                    for p in render_figures(
                        stage_dir, case3_trace, case3_wp_events, case3_ext, case4_trace, case5_trace
                    )
                ]
            except ImportError as exc:
                print(f"[WARN] matplotlib unavailable, skipped plots: {exc}")

        summary = {
            "suite": "demo_console real-UDP control & safety verification",
            "batch_utc": batch_utc,
            "transport": "AF_INET/SOCK_DGRAM loopback (127.0.0.1)",
            "clock_model": "discrete_20hz_logic_time_not_wall_clock",
            "plant_model": "first_order_kinematic_local_udp",
            "disclosure": (
                "Uses real OS UDP sockets, byte-accurate MAVLink v2 13 B native signing, and "
                "SafetyStateMachine identical to demo_console/live_runtime.py; flight dynamics "
                "are a first-order kinematic model stepped at discrete 20 Hz logic time (NOT PX4 SITL Gazebo flight)."
            ),
            "dt_s": DT,
            "scenarios": scenarios,
            "extended_checks": case3_ext,
            "figures": figures,
            "all_passed": all_passed,
        }

        if not all_passed:
            sys.stderr.write("[FAIL] One or more verification checks failed; existing results were NOT overwritten:\n")
            for sc in scenarios:
                for c in sc["checks"]:
                    if not c["ok"]:
                        sys.stderr.write(f"  {sc['scenario']}.{c['name']}: expected {c['expected']}, got {c['actual']}\n")
            for c in case3_ext["assertions"]:
                if not c["ok"]:
                    sys.stderr.write(f"  Case3_Extended.{c['name']}: expected {c['expected']}, got {c['actual']}\n")
            raise SystemExit(1)

        summary_stage = os.path.join(stage_dir, "udp_verification_summary.json")
        with open(summary_stage, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        # Atomic batch publish: clean stale plots when --no-plots, then move staged files into out_dir
        if args.no_plots:
            for png in ("ctrl_case3_interception.png", "ctrl_case4_alert_speed.png", "ctrl_case5_isolated_return.png"):
                stale = os.path.join(args.out_dir, png)
                if os.path.exists(stale):
                    os.remove(stale)
        for fname in os.listdir(stage_dir):
            src = os.path.join(stage_dir, fname)
            dst = os.path.join(args.out_dir, fname)
            shutil.move(src, dst)

    pass_sc = sum(1 for sc in scenarios if sc["pass"])
    pass_ext = sum(1 for c in case3_ext["checks"] if c["check_pass"])
    print(f"[PASS] Real-UDP verification suite: {pass_sc}/{len(scenarios)} scenarios + {pass_ext}/{len(case3_ext['checks'])} extended checks passed.")
    for sc in scenarios:
        print(
            f"  - {sc['scenario']:<30} udp={sc['udp_received']}/{sc['udp_sent']} "
            f"rejects={sc['reject_total']} transitions={len(sc['transitions'])}"
        )
    print(f"Summary saved: {os.path.join(args.out_dir, 'udp_verification_summary.json')}")
    if figures:
        print(f"Figures saved: {', '.join(figures)}")


if __name__ == "__main__":
    main()
