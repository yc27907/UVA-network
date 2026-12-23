#!/usr/bin/env python3
"""Local pure-Python closed-loop simulator for Cases 3, 4, and 5 (zero ROS 2 / Gazebo dependency).

Runs the exact same MavlinkV2Signer, MavlinkV2Verifier, and SafetyStateMachine used by the
ROS 2 nodes against a first-order quadrotor kinematic plant, exporting CSV logs identical to
safety_state_machine_node for rapid pre-deployment verification.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import sys

# Support direct script invocation without installing package
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from px4_ros2_security.mavlink_signer import (
    MSG_ID_AUTH_HEARTBEAT,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
    MavlinkV2Signer,
    MavlinkV2Verifier,
    decode_waypoint_payload,
    encode_auth_heartbeat_payload,
    encode_waypoint_payload,
)
from px4_ros2_security.safety_logic import SafetyConfig, SafetyStateMachine

KEY = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff")
WRONG_KEY = bytes.fromhex("ffeeddccbbaa99887766554433221100ffeeddccbbaa99887766554433221100")


def run_mock_scenario(out_csv: str) -> dict:
    signer = MavlinkV2Signer(KEY, link_id=1, sysid=255)
    verifier = MavlinkV2Verifier(KEY, trusted_link_id=1, trusted_sysid=255)
    sm = SafetyStateMachine(SafetyConfig(), home_ned=(0.0, 0.0, 0.0))

    pos = [0.0, 0.0, -2.5]
    vel = [0.0, 0.0, 0.0]
    dt = 0.05  # 20 Hz
    total_s = 38.0
    next_hb_t = 0.0
    hb_seq = 1
    hb_active = True
    saved_valid_wp_frame: bytes | None = None
    landed_t: float | None = None

    def inject_frame(t: float, raw: bytes) -> str:
        res = verifier.verify(raw)
        if not res.ok or res.frame is None:
            sm.on_signature_reject(t, res.reason)
            return f"REJECT:{res.reason}"
        if res.frame.msgid == MSG_ID_AUTH_HEARTBEAT:
            sm.on_auth_heartbeat(t)
            return "ACCEPT:HB"
        x, y, z, _ = decode_waypoint_payload(res.frame.payload)
        ok = sm.on_verified_waypoint(t, x, y, z)
        return "ACCEPT:WP" if ok else "IGNORED:WP"

    os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
    events: list[tuple[float, str]] = []

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "t_s", "state", "latched", "speed_limit_mps", "horiz_speed_mps",
                "pos_x", "pos_y", "pos_z", "tgt_x", "tgt_y", "tgt_z",
                "reject_total", "request_land",
            ]
        )

        steps = int(total_s / dt)
        for k in range(steps + 1):
            t = round(k * dt, 3)

            # 1 Hz signed confirmation stream
            if hb_active and t >= next_hb_t - 1e-6:
                hb_frame = signer.build_frame(
                    MSG_ID_AUTH_HEARTBEAT,
                    encode_auth_heartbeat_payload(hb_seq, 1),
                    signed=True,
                    timestamp_10us=signer.next_timestamp(1700000000.0 + t),
                )
                inject_frame(t, hb_frame)
                hb_seq += 1
                next_hb_t += 1.0

            # t=1.0 s: Valid outbound waypoint (40, 0, -2.5)
            if abs(t - 1.0) < 1e-6:
                saved_valid_wp_frame = signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(40.0, 0.0, -2.5),
                    signed=True,
                    timestamp_10us=signer.next_timestamp(1700000000.0 + t),
                )
                events.append((t, inject_frame(t, saved_valid_wp_frame)))

            # Case 3 (t=3.0, 3.5, 4.0): Unsigned, bad signature, exact replay
            if abs(t - 3.0) < 1e-6:
                f_u = signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(99.0, 99.0, -2.5),
                    signed=False,
                )
                events.append((t, inject_frame(t, f_u)))
            if abs(t - 3.5) < 1e-6:
                f_b = signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(88.0, -88.0, -2.5),
                    signed=True,
                    timestamp_10us=signer.next_timestamp(1700000000.0 + t),
                    override_key=WRONG_KEY,
                )
                events.append((t, inject_frame(t, f_b)))
            if abs(t - 4.0) < 1e-6 and saved_valid_wp_frame is not None:
                # 3rd reject in 5 s window -> also triggers Case 4 ALERT!
                events.append((t, inject_frame(t, saved_valid_wp_frame)))

            # t=12.0 s: Case 5 cut 1 Hz auth heartbeat -> latch at ~17.0 s
            if abs(t - 12.0) < 1e-6:
                hb_active = False
                events.append((t, "LINK_CUT"))

            # t=19.0 s: Resume valid 1 Hz heartbeat stream (immediate HB delivered at t=19.0 s)
            if abs(t - 19.0) < 1e-6:
                hb_active = True
                next_hb_t = t
                hb_frame = signer.build_frame(
                    MSG_ID_AUTH_HEARTBEAT,
                    encode_auth_heartbeat_payload(hb_seq, 1),
                    signed=True,
                    timestamp_10us=signer.next_timestamp(1700000000.0 + t),
                )
                events.append((t, f"HB_RESUME:{inject_frame(t, hb_frame)}"))
                hb_seq += 1
                next_hb_t = t + 1.0

            # t=21.0 s: Strictly AFTER heartbeat stream resumed, send valid signed waypoint -> MUST stay latched
            if abs(t - 21.0) < 1e-6:
                f_late = signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(60.0, 0.0, -2.5),
                    signed=True,
                    timestamp_10us=signer.next_timestamp(1700000000.0 + t),
                )
                events.append((t, inject_frame(t, f_late)))

            out = sm.step(t, dt, tuple(pos), tuple(vel))

            # Simple first-order quadrotor velocity tracking plant
            if out.request_land:
                # Descend vertically at 0.8 m/s until z = 0
                vel[0] *= 0.85
                vel[1] *= 0.85
                vel[2] = 0.8 if pos[2] < -0.02 else 0.0
                pos[2] = min(0.0, pos[2] + vel[2] * dt)
                if pos[2] >= -0.02 and landed_t is None:
                    landed_t = t
            else:
                alpha = 0.25
                for i in range(3):
                    vel[i] += alpha * (out.command_vel_ned[i] - vel[i])
                    pos[i] += vel[i] * dt

            horiz_v = math.hypot(vel[0], vel[1])
            w.writerow(
                [
                    f"{t:.3f}",
                    out.state.value,
                    int(out.latched),
                    f"{out.speed_limit_mps:.2f}",
                    f"{horiz_v:.3f}",
                    f"{pos[0]:.3f}",
                    f"{pos[1]:.3f}",
                    f"{pos[2]:.3f}",
                    f"{out.target_ned[0]:.3f}",
                    f"{out.target_ned[1]:.3f}",
                    f"{out.target_ned[2]:.3f}",
                    sm.total_reject_count,
                    int(out.request_land),
                ]
            )

    summary = {
        "csv": out_csv,
        "final_pos_ned": tuple(round(v, 3) for v in pos),
        "final_state": sm.state.value,
        "latched": sm.latched,
        "total_rejects": sm.total_reject_count,
        "landed_t": landed_t,
        "events": events,
    }
    return summary


def run_clean_baseline(out_csv: str) -> dict:
    """Run an attack-free normal mission baseline for side-by-side comparison."""
    signer = MavlinkV2Signer(KEY, link_id=1, sysid=255)
    verifier = MavlinkV2Verifier(KEY, trusted_link_id=1, trusted_sysid=255)
    sm = SafetyStateMachine(SafetyConfig(), home_ned=(0.0, 0.0, 0.0))

    pos = [0.0, 0.0, -2.5]
    vel = [0.0, 0.0, 0.0]
    dt = 0.05
    total_s = 20.0
    next_hb_t = 0.0
    hb_seq = 1

    os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "t_s", "state", "latched", "speed_limit_mps", "horiz_speed_mps",
                "pos_x", "pos_y", "pos_z", "tgt_x", "tgt_y", "tgt_z",
                "reject_total", "request_land",
            ]
        )
        for k in range(int(total_s / dt) + 1):
            t = round(k * dt, 3)
            if t >= next_hb_t - 1e-6:
                hb_frame = signer.build_frame(
                    MSG_ID_AUTH_HEARTBEAT,
                    encode_auth_heartbeat_payload(hb_seq, 1),
                    signed=True,
                    timestamp_10us=signer.next_timestamp(1700000000.0 + t),
                )
                res = verifier.verify(hb_frame)
                if res.ok:
                    sm.on_auth_heartbeat(t)
                hb_seq += 1
                next_hb_t += 1.0
            if abs(t - 1.0) < 1e-6:
                wp_frame = signer.build_frame(
                    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                    encode_waypoint_payload(40.0, 0.0, -2.5),
                    signed=True,
                    timestamp_10us=signer.next_timestamp(1700000000.0 + t),
                )
                res = verifier.verify(wp_frame)
                if res.ok and res.frame is not None:
                    x, y, z, _ = decode_waypoint_payload(res.frame.payload)
                    sm.on_verified_waypoint(t, x, y, z)
            out = sm.step(t, dt, tuple(pos), tuple(vel))
            alpha = 0.25
            for i in range(3):
                vel[i] += alpha * (out.command_vel_ned[i] - vel[i])
                pos[i] += vel[i] * dt
            w.writerow(
                [
                    f"{t:.3f}", out.state.value, int(out.latched),
                    f"{out.speed_limit_mps:.2f}", f"{math.hypot(vel[0], vel[1]):.3f}",
                    f"{pos[0]:.3f}", f"{pos[1]:.3f}", f"{pos[2]:.3f}",
                    f"{out.target_ned[0]:.3f}", f"{out.target_ned[1]:.3f}", f"{out.target_ned[2]:.3f}",
                    sm.total_reject_count, int(out.request_land),
                ]
            )

    return {
        "csv": out_csv,
        "final_pos_ned": tuple(round(v, 3) for v in pos),
        "final_state": sm.state.value,
        "latched": sm.latched,
        "total_rejects": sm.total_reject_count,
        "accepted_waypoints": sm.total_accepted_waypoints,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Local mock flight sim for Cases 3/4/5")
    parser.add_argument("--out-dir", default="/tmp/px4_mock_logs")
    args = parser.parse_args()
    clean = run_clean_baseline(os.path.join(args.out_dir, "clean_baseline.csv"))
    print("=== Clean Baseline Summary ===")
    for k, v in clean.items():
        print(f"  {k}: {v}")
    out_csv = os.path.join(args.out_dir, "mock_cases_3_4_5.csv")
    summary = run_mock_scenario(out_csv)
    print("\n=== Local Closed-Loop Mock Flight Simulation Summary (Cases 3/4/5) ===")
    for k, v in summary.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
