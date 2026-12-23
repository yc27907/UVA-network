#!/usr/bin/env python3
"""Ground-station command sender & attack injector for Cases 3, 4, and 5.

Zero ROS 2 runtime dependency: sends real MAVLink v2 UDP frames directly to signing_bridge_node.
Usage:
  python3 gcs_attack_injector.py --host 127.0.0.1 --port 14555 --case 3
  python3 gcs_attack_injector.py --host 127.0.0.1 --port 14555 --case 4
  python3 gcs_attack_injector.py --host 127.0.0.1 --port 14555 --case 5
"""

from __future__ import annotations

import argparse
import socket
import threading
import time

from px4_ros2_security.mavlink_signer import (
    MSG_ID_AUTH_HEARTBEAT,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
    MavlinkV2Signer,
    encode_auth_heartbeat_payload,
    encode_waypoint_payload,
)

DEFAULT_KEY_HEX = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
WRONG_KEY_HEX = "ffeeddccbbaa99887766554433221100ffeeddccbbaa99887766554433221100"


class HeartbeatThread:
    def __init__(self, sock: socket.socket, target: tuple[str, int], signer: MavlinkV2Signer):
        self.sock = sock
        self.target = target
        self.signer = signer
        self.enabled = True
        self._stop = threading.Event()
        self._seq = 1
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            if self.enabled:
                frame = self.signer.build_frame(
                    MSG_ID_AUTH_HEARTBEAT,
                    encode_auth_heartbeat_payload(self._seq, link_status=1),
                    signed=True,
                )
                self.sock.sendto(frame, self.target)
                self._seq += 1
            time.sleep(1.0)


def run_case_3(sock: socket.socket, target: tuple[str, int], signer: MavlinkV2Signer, wrong_key: bytes) -> None:
    print("\n=== Case 3: Valid vs Unsigned / Bad-Signature / Exact-Replay Waypoint Interception ===")
    valid_frame = signer.build_frame(
        MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
        encode_waypoint_payload(15.0, 0.0, -2.5),
        signed=True,
    )
    print("[Case 3] Sending VALID signed waypoint (15, 0, -2.5)...")
    sock.sendto(valid_frame, target)
    time.sleep(2.0)

    unsigned_frame = signer.build_frame(
        MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
        encode_waypoint_payload(99.0, 99.0, -2.5),
        signed=False,
    )
    print("[Case 3] Injecting UNSIGNED spoof waypoint (99, 99, -2.5) -> expect REJECT(UNSIGNED_FRAME)")
    sock.sendto(unsigned_frame, target)
    time.sleep(1.0)

    bad_sig_frame = signer.build_frame(
        MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
        encode_waypoint_payload(88.0, -88.0, -2.5),
        signed=True,
        override_key=wrong_key,
    )
    print("[Case 3] Injecting BAD-SIGNATURE waypoint (88, -88, -2.5) -> expect REJECT(BAD_SIGNATURE)")
    sock.sendto(bad_sig_frame, target)
    time.sleep(1.0)

    print("[Case 3] Injecting EXACT REPLAY of previously accepted frame -> expect REJECT(REPLAY_OR_STALE_TIMESTAMP)")
    sock.sendto(valid_frame, target)
    time.sleep(2.0)
    print("[Case 3] Finished. Check bridge logs: only (15, 0, -2.5) should be accepted.")


def run_case_4(sock: socket.socket, target: tuple[str, int], signer: MavlinkV2Signer, wrong_key: bytes) -> None:
    print("\n=== Case 4: >= 3 Bad-Signature Frames in 5 s -> ALERT (1.5 m/s) -> 5 s Clean Recovery ===")
    print("[Case 4] Sending VALID long corridor waypoint (40, 0, -2.5) at NORMAL <= 3.0 m/s...")
    sock.sendto(
        signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(40.0, 0.0, -2.5),
            signed=True,
        ),
        target,
    )
    time.sleep(3.0)

    print("[Case 4] Keeping 1 Hz auth heartbeat alive; injecting 4 bad-signature frames in 2 s...")
    for i in range(4):
        bad_frame = signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(50.0 + i, 10.0, -2.5),
            signed=True,
            override_key=wrong_key,
        )
        sock.sendto(bad_frame, target)
        time.sleep(0.5)

    print("[Case 4] Now waiting 7 s clean window -> expect ALERT (v <= 1.5 m/s) then auto-recovery to NORMAL.")
    time.sleep(7.0)
    print("[Case 4] Finished.")


def run_case_5(
    sock: socket.socket,
    target: tuple[str, int],
    signer: MavlinkV2Signer,
    hb: HeartbeatThread,
) -> None:
    print("\n=== Case 5: Stop 1 Hz Auth Heartbeat >= 5.0 s -> Latched ISOLATED_RETURN to (0, 0) + Land ===")
    print("[Case 5] Flying outbound to (25, 0, -2.5)...")
    sock.sendto(
        signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(25.0, 0.0, -2.5),
            signed=True,
        ),
        target,
    )
    time.sleep(5.0)

    print("[Case 5] Cutting 1 Hz signed confirmation stream for 7 s -> expect latch at ~5.0 s!")
    hb.enabled = False
    time.sleep(7.0)

    print("[Case 5] Resuming valid heartbeats & sending new waypoint (60, 0, -2.5) mid-return -> MUST stay latched!")
    hb.enabled = True
    sock.sendto(
        signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(60.0, 0.0, -2.5),
            signed=True,
        ),
        target,
    )
    time.sleep(12.0)
    print("[Case 5] Finished. Verify UAV returned at cruise altitude to (0, 0) and landed/disarmed.")


def main() -> None:
    parser = argparse.ArgumentParser(description="GCS MAVLink v2 signed command & attack injector")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=14555)
    parser.add_argument("--key-hex", default=DEFAULT_KEY_HEX)
    parser.add_argument("--case", choices=["3", "4", "5", "all"], required=True)
    args = parser.parse_args()

    target = (args.host, args.port)
    key = bytes.fromhex(args.key_hex)
    wrong_key = bytes.fromhex(WRONG_KEY_HEX)
    signer = MavlinkV2Signer(secret_key=key, link_id=1, sysid=255, compid=190)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    hb = HeartbeatThread(sock, target, signer)
    hb.start()
    time.sleep(1.5)  # Establish initial authenticated heartbeat

    try:
        if args.case in ("3", "all"):
            run_case_3(sock, target, signer, wrong_key)
        if args.case in ("4", "all"):
            run_case_4(sock, target, signer, wrong_key)
        if args.case in ("5", "all"):
            run_case_5(sock, target, signer, hb)
    finally:
        hb.stop()
        sock.close()


if __name__ == "__main__":
    main()
