#!/usr/bin/env python3
"""Parse safety_state_machine_node / mock_flight_sim CSV log and generate clean monochrome plots."""

from __future__ import annotations

import argparse
import csv
import math
import os


def load_csv(path: str) -> list[dict[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze PX4 security flight CSV log")
    parser.add_argument("--csv", required=True, help="Path to flight_security_log.csv")
    parser.add_argument("--out-png", default="", help="Optional PNG output path")
    args = parser.parse_args()

    rows = load_csv(args.csv)
    if not rows:
        print("Empty CSV log.")
        return

    ts = [float(r["t_s"]) for r in rows]
    states = [r["state"] for r in rows]
    v_lim = [float(r["speed_limit_mps"]) for r in rows]
    v_act = [float(r["horiz_speed_mps"]) for r in rows]
    px = [float(r["pos_x"]) for r in rows]
    py = [float(r["pos_y"]) for r in rows]
    alt = [-float(r["pos_z"]) for r in rows]  # Upward altitude from NED z

    transitions = []
    for i in range(1, len(rows)):
        if states[i] != states[i - 1]:
            transitions.append((ts[i], states[i - 1], states[i]))

    print(f"Loaded {len(rows)} samples ({ts[0]:.2f}s .. {ts[-1]:.2f}s)")
    print("State transitions:")
    for t_s, old_s, new_s in transitions:
        print(f"  t={t_s:6.2f}s : {old_s} -> {new_s}")
    final_xy_err = math.hypot(px[-1], py[-1])
    print(f"Final position NED=({px[-1]:.3f}, {py[-1]:.3f}, {-alt[-1]:.3f}), XY err to (0,0) = {final_xy_err:.3f} m")
    print(f"Total signature rejects = {rows[-1]['reject_total']}")

    if args.out_png:
        import matplotlib.pyplot as plt

        fig, axes = plt.subplots(3, 1, figsize=(8.2, 6.8), sharex=True, dpi=150)

        axes[0].plot(ts, v_lim, "k--", linewidth=1.2, label="Speed limit (m/s)")
        axes[0].plot(ts, v_act, "k-", linewidth=1.3, label="Actual horiz speed (m/s)")
        axes[0].set_ylabel("Speed (m/s)")
        axes[0].legend(loc="upper right", fontsize=8)
        axes[0].grid(True, linestyle=":", alpha=0.5)

        axes[1].plot(ts, px, "k-", linewidth=1.3, label="North X (m)")
        axes[1].plot(ts, py, "k:", linewidth=1.2, label="East Y (m)")
        axes[1].set_ylabel("Corridor Pos (m)")
        axes[1].legend(loc="upper right", fontsize=8)
        axes[1].grid(True, linestyle=":", alpha=0.5)

        axes[2].plot(ts, alt, "k-", linewidth=1.3, label="Altitude -Z (m)")
        axes[2].set_ylabel("Altitude (m)")
        axes[2].set_xlabel("Time (s)")
        axes[2].legend(loc="upper right", fontsize=8)
        axes[2].grid(True, linestyle=":", alpha=0.5)

        for t_s, _, new_s in transitions:
            for ax in axes:
                ax.axvline(t_s, color="#555555", linestyle="-.", linewidth=0.9)
            axes[0].text(t_s + 0.2, max(v_lim) * 0.88, new_s, fontsize=7.5)

        fig.suptitle("PX4/ROS 2 Signing Bridge & Safety State Machine Flight Log", fontsize=10.5)
        plt.tight_layout()
        os.makedirs(os.path.dirname(args.out_png) or ".", exist_ok=True)
        fig.savefig(args.out_png)
        print(f"Saved plot to {args.out_png}")


if __name__ == "__main__":
    main()
