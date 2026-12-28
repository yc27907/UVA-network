#!/usr/bin/env python3
"""Verify WorkshopCorridor 6+1 node coordinates against Exp 1 FreeSpacePathLoss model (R = 786 m)."""

from __future__ import annotations

import math

LAMBDA_M = 0.12438  # 2.412 GHz
TX_POWER_DBM = 13.0103  # 20 mW
SENSITIVITY_DBM = -85.0
EXP1_MEASURED_RANGE_M = 786.0

NODES = {
    "N0": (0.0, 450.0),
    "N1": (440.0, 865.0),
    "N2": (900.0, 865.0),
    "N3": (460.0, 35.0),
    "N4": (900.0, 35.0),
    "N5": (1350.0, 450.0),
}

EXPECTED_EDGES = {
    ("N0", "N1"),
    ("N1", "N2"),
    ("N2", "N5"),
    ("N0", "N3"),
    ("N3", "N4"),
    ("N4", "N5"),
}

SPOOFER_N6 = (220.0, 680.0)


def dist(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


def rx_power_dbm(d_m: float) -> float:
    fspl = 20.0 * math.log10(4.0 * math.pi * d_m / LAMBDA_M)
    return TX_POWER_DBM - fspl


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise SystemExit(f"[FAIL] {msg}")


def main() -> None:
    names = list(NODES.keys())
    actual_edges = set()

    print("=== WorkshopCorridor 6+1 Node Geometry & FreeSpacePathLoss Audit (21 Pairs) ===")
    print(f"Model: Tx={TX_POWER_DBM:.2f} dBm (20 mW), Sensitivity={SENSITIVITY_DBM:.1f} dBm, Range R={EXP1_MEASURED_RANGE_M:.0f} m\n")
    print(f"{'Pair':<10} {'Dist (m)':>10} {'P_rx (dBm)':>12} {'Margin (dB)':>12} {'Link?':>8}")
    print("-" * 58)

    min_non_adj = float("inf")
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            u, v = names[i], names[j]
            d = dist(NODES[u], NODES[v])
            prx = rx_power_dbm(d)
            margin = prx - SENSITIVITY_DBM
            reachable = d <= EXP1_MEASURED_RANGE_M
            if reachable:
                actual_edges.add((u, v))
            else:
                min_non_adj = min(min_non_adj, d)
            print(f"{u}-{v:<7} {d:10.1f} {prx:12.2f} {margin:+12.2f} {'YES' if reachable else 'NO':>8}")

    require(
        actual_edges == EXPECTED_EDGES,
        f"Topology mismatch!\n  Expected: {sorted(EXPECTED_EDGES)}\n  Actual:   {sorted(actual_edges)}",
    )

    print("\n--- External Spoofer N6 (220, 680) Physical Reachability (6 Pairs, Case 1 unicasts to N0) ---")
    n6_reachable = []
    for name in names:
        d = dist(SPOOFER_N6, NODES[name])
        prx = rx_power_dbm(d)
        margin = prx - SENSITIVITY_DBM
        ok = d <= EXP1_MEASURED_RANGE_M
        if ok:
            n6_reachable.append(name)
        print(f"N6-{name:<7} {d:10.1f} {prx:12.2f} {margin:+12.2f} {'YES' if ok else 'NO':>8}")

    require("N0" in n6_reachable, "N6 must reach N0!")
    require("N5" not in n6_reachable, "N6 must not reach N5 directly!")
    print(f"\n[PASS] 6-node legal dual-corridor adjacency exact (min non-adjacent = {min_non_adj:.1f} m >= 830.0 m);")
    print(f"       N6 physically reaches {n6_reachable} (cannot reach N5); Case 1 unicasts spoofed RREP to N0.")


if __name__ == "__main__":
    main()
