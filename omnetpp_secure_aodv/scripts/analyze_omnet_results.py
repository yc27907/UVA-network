#!/usr/bin/env python3
"""Parse OMNeT++ .sca/.vec result files, export omnet_summary.json, and plot comparisons."""

from __future__ import annotations

import argparse
import glob
import json
import os
from collections import defaultdict


def parse_sca_file(path: str) -> dict[str, dict[str, float]]:
    data: dict[str, dict[str, float]] = defaultdict(dict)
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("scalar "):
                parts = line.strip().split(None, 3)
                if len(parts) == 4:
                    _, mod, name, val_s = parts
                    try:
                        data[mod][name] = float(val_s)
                    except ValueError:
                        pass
    return data


def parse_vec_file(path: str) -> dict[tuple[str, str], list[tuple[float, float]]]:
    """Return {(module, vector_name): [(simtime, value), ...]}."""
    vec_meta: dict[str, tuple[str, str]] = {}
    series: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    if not os.path.exists(path):
        return series
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("vector "):
                parts = line.strip().split()
                if len(parts) >= 4:
                    vid, mod, name = parts[1], parts[2], parts[3]
                    vec_meta[vid] = (mod, name)
            elif line and line[0].isdigit():
                parts = line.strip().split()
                if len(parts) >= 4 and parts[0] in vec_meta:
                    mod, name = vec_meta[parts[0]]
                    try:
                        t_s = float(parts[2])
                        val = float(parts[3])
                        series[(mod, name)].append((t_s, val))
                    except ValueError:
                        pass
    return series


def parse_results_dir(results_dir: str) -> list[dict]:
    sca_files = sorted(glob.glob(os.path.join(results_dir, "*.sca")))
    rows: list[dict] = []
    for sca in sca_files:
        cfg_raw = os.path.basename(sca).replace(".sca", "")
        cfg = cfg_raw.split("-#")[0]
        metrics = parse_sca_file(sca)
        vec_path = sca[:-4] + ".vec"
        vecs = parse_vec_file(vec_path)

        ping_tx = 0.0
        ping_rx = 0.0
        hmac_pass = 0.0
        hmac_drop = 0.0
        blocked_hop_drop = 0.0
        blackhole_data_drop = 0.0
        verify_disproved = 0.0
        probe_tx = 0.0
        probe_ack = 0.0
        probe_timeout = 0.0
        switches = 0.0

        for mod, kv in metrics.items():
            if mod.endswith(".n0.app[0]"):
                ping_tx = kv.get("pingTxSeq:count", 0.0)
                ping_rx = kv.get("pingRxSeq:count", kv.get("rtt:count", 0.0))
            if mod.endswith(".secGuard"):
                hmac_pass += kv.get("rrepHmacPassed:count", 0.0)
                hmac_drop += kv.get("rrepHmacDropped:count", 0.0)
                blocked_hop_drop += kv.get("rrepBlockedHopDropped:count", 0.0)
                blackhole_data_drop += kv.get("blackholeDataDropped:count", 0.0)
            if mod.endswith(".n0.edgeProbe"):
                probe_tx = kv.get("probeSent:count", 0.0)
                probe_ack = kv.get("probeAcked:count", 0.0)
                probe_timeout = kv.get("probeTimeoutCount:count", 0.0)
                switches = kv.get("routeSwitchTriggered:count", 0.0)
                verify_disproved = kv.get("verifyDisproved:count", 0.0)

        # Match replies to the send window by sequence, not arrival time.
        sent, received = {}, {}
        acks = []
        rtt_points: list[tuple[float, float]] = []
        switch_times: list[float] = []
        next_hop_series: list[tuple[float, int]] = []
        for (mod, name), pts in vecs.items():
            if mod.endswith(".n0.app[0]") and name == "pingTxSeq:vector":
                sent = {int(v): t for t, v in pts}
            elif mod.endswith(".n0.app[0]") and name == "pingRxSeq:vector":
                received = {int(v): t for t, v in pts}
            elif mod.endswith(".n0.edgeProbe") and name == "probeAcked:vector":
                acks = [t for t, _ in pts]
            elif mod.endswith(".n0.app[0]") and name == "rtt:vector":
                rtt_points = pts
            elif mod.endswith(".n0.edgeProbe") and name.startswith("routeSwitchTriggered"):
                switch_times = [round(t, 2) for t, _ in pts]
            elif mod.endswith(".n0.edgeProbe") and name.startswith("activeNextHopId"):
                next_hop_series = [(round(t, 2), int(v)) for t, v in pts]

        if not sent or len(sent) != ping_tx or len(received) != ping_rx or received.keys() - sent.keys():
            raise ValueError(f"{cfg}: missing or inconsistent Ping scalar/vector pairs")
        if len(rtt_points) != ping_rx or len(acks) != probe_ack or not next_hop_series:
            raise ValueError(f"{cfg}: incomplete RTT or probe vectors")
        post = {seq for seq, t in sent.items() if t >= 14}
        if not post:
            raise ValueError(f"{cfg}: empty post-14s observation window")
        post_attack_rx = len(post & received.keys())
        post_attack_pdr = post_attack_rx / len(post) * 100
        overall_pdr = ping_rx / ping_tx * 100
        switch = switch_times[0] if switch_times else None
        first_ack = next((t for t in acks if switch is not None and t > switch), None)
        first_ping = min((t for t in received.values() if switch is not None and t > switch), default=None)

        rows.append(
            {
                "config": cfg,
                "ping_rx": int(ping_rx),
                "ping_tx": int(ping_tx),
                "pdr_pct": round(overall_pdr, 1),
                "post_attack_rx": post_attack_rx,
                "post_attack_tx": len(post),
                "first_ack_after_switch_s": first_ack,
                "first_ping_after_switch_s": first_ping,
                "post_attack_pdr_pct": round(post_attack_pdr, 1),
                "rrep_hmac_passed": int(hmac_pass),
                "rrep_hmac_dropped": int(hmac_drop),
                "rrep_blocked_hop_dropped": int(blocked_hop_drop),
                "verify_disproved": int(verify_disproved),
                "blackhole_data_dropped": int(blackhole_data_drop),
                "probe_sent": int(probe_tx),
                "probe_acked": int(probe_ack),
                "probe_timeout": int(probe_timeout),
                "route_switches": int(switches),
                "switch_times_s": switch_times,
                "rtt_series": [[round(t, 2), round(r * 1000.0, 2)] for t, r in rtt_points],
                "next_hop_series": next_hop_series,
            }
        )
    return rows


def summarize_results(results_dir: str) -> None:
    rows = parse_results_dir(results_dir)
    if not rows:
        print(f"No .sca files found in {results_dir}. Run ./run_all_cases.sh first.")
        raise SystemExit(1)

    print(
        f"{'Config':<28} {'PingRx/Tx':>10} {'PDR':>7} {'Post14s':>8} "
        f"{'HMACDrop':>9} {'BlkDrop':>8} {'BHData':>7} {'Verify':>7} {'Sw':>4}"
    )
    print("-" * 100)
    for r in rows:
        print(
            f"{r['config']:<28} {r['ping_rx']:>4}/{r['ping_tx']:<5} {r['pdr_pct']:6.1f}% "
            f"{r['post_attack_pdr_pct']:7.1f}% {r['rrep_hmac_dropped']:>9} "
            f"{r['rrep_blocked_hop_dropped']:>8} {r['blackhole_data_dropped']:>7} "
            f"{r['verify_disproved']:>7} {r['route_switches']:>4}"
        )

    out_json = os.path.join(results_dir, "omnet_summary.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"configs": rows}, f, ensure_ascii=False, indent=2)
    print(f"\nSaved summary JSON to: {out_json}")

    try:
        import matplotlib.pyplot as plt

        # 1. PDR comparison bar chart
        labels = [r["config"].replace("Case2b_Blackhole", "2b: ").replace("_", ": ") for r in rows]
        pdrs = [r["pdr_pct"] for r in rows]
        fig, ax = plt.subplots(figsize=(8.4, 4.2), dpi=150)
        x = range(len(rows))
        bars = ax.bar([i-.19 for i in x], pdrs, color="#17365d", width=.38, label="Full run")
        late = ax.bar([i+.19 for i in x], [r["post_attack_pdr_pct"] for r in rows],
                      color="#109584", width=.38, label="Sent from 14 s")
        ax.set_xticks(list(x), labels)
        ax.legend(loc="upper center", ncol=2, frameon=False)
        ax.set_ylim(0, 127)
        ax.set_ylabel("End-to-End Ping PDR (%)")
        ax.set_title("OMNeT++ 6.2.0 / INET 4.5.4 Dual-Corridor AODV Defense Comparison")
        ax.grid(axis="y", linestyle="--", color="#CCCCCC", alpha=0.7)
        for bar in [*bars, *late]:
            val = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2.0, val + 2.5, f"{val:.1f}%", ha="center", fontsize=8.5)
        plt.xticks(rotation=16, ha="right", fontsize=8)
        plt.tight_layout()
        out_pdr_png = os.path.join(results_dir, "omnet_pdr_comparison.png")
        fig.savefig(out_pdr_png)
        plt.close(fig)
        print(f"Saved PDR chart to: {out_pdr_png}")

        # 2. Monochrome Blackhole timeline (RTT receptions vs sim time)
        bh_no = next((r for r in rows if r["config"] == "Case2b_BlackholeNoDefense"), None)
        bh_on = next((r for r in rows if r["config"] == "Case2b_BlackholeDefense"), None)
        if bh_no and bh_on and (bh_no["rtt_series"] or bh_on["rtt_series"]):
            fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.2, 5.2), sharex=True, dpi=150)
            if bh_no["rtt_series"]:
                tx = [p[0] for p in bh_no["rtt_series"]]
                ty = [p[1] for p in bh_no["rtt_series"]]
                ax1.stem(tx, ty, linefmt="k-", markerfmt="ko", basefmt=" ")
            ax1.axvline(12.0, color="#000000", linestyle="--", linewidth=1.0, label="Attack t=12s")
            ax1.set_ylabel("RTT (ms)")
            ax1.set_title("Case 2b No Defense (N1 Blackhole Drops Traffic)")
            ax1.legend(loc="upper right", fontsize=8)
            ax1.grid(True, linestyle=":", color="#CCCCCC")

            if bh_on["rtt_series"]:
                tx2 = [p[0] for p in bh_on["rtt_series"]]
                ty2 = [p[1] for p in bh_on["rtt_series"]]
                ax2.stem(tx2, ty2, linefmt="k-", markerfmt="ko", basefmt=" ")
            ax2.axvline(12.0, color="#000000", linestyle="--", linewidth=1.0, label="Attack t=12s")
            for sw_t in bh_on["switch_times_s"]:
                ax2.axvline(sw_t, color="#444444", linestyle="-.", linewidth=1.1, label=f"Switch t={sw_t}s")
            ax2.set_ylabel("RTT (ms)")
            ax2.set_xlabel("Simulation Time (s)")
            ax2.set_title("Case 2b Defense ON (Switch to Backup Corridor N3->N4)")
            ax2.legend(loc="upper right", fontsize=8)
            ax2.grid(True, linestyle=":", color="#CCCCCC")
            plt.tight_layout()
            out_tl_png = os.path.join(results_dir, "omnet_blackhole_timeline.png")
            fig.savefig(out_tl_png)
            plt.close(fig)
            print(f"Saved timeline chart to: {out_tl_png}")
    except ImportError:
        print("(matplotlib not installed; skipped PNG generation)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze OMNeT++ SecureAODV .sca/.vec results")
    parser.add_argument("--results-dir", default="simulations/results", help="Path to results directory")
    args = parser.parse_args()
    summarize_results(args.results_dir)


if __name__ == "__main__":
    main()
