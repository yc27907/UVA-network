"""Validate the frozen five-run dataset without re-running OMNeT++."""
import json
import struct
from pathlib import Path
from analyze_omnet_results import parse_results_dir

ROOT = Path(__file__).resolve().parents[1] / "simulations" / "results"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def frames(path):
    with path.open("rb") as f:
        header = f.read(24)
        endian = {b"\xd4\xc3\xb2\xa1": "<", b"\xa1\xb2\xc3\xd4": ">",
                  b"\x4d\x3c\xb2\xa1": "<", b"\xa1\xb2\x3c\x4d": ">"}[header[:4]]
        count = 0
        while h := f.read(16):
            _, _, size, original = struct.unpack(endian + "4I", h)
            require(0 < size <= original and len(f.read(size)) == size, path)
            count += 1
        return count


def main():
    rows = parse_results_dir(str(ROOT))
    saved = json.loads((ROOT / "omnet_summary.json").read_text(encoding="utf8"))
    require(json.loads(json.dumps(rows)) == saved["configs"], "Stale JSON")
    cases = {r["config"]: r for r in rows}
    require(len(cases) == len(rows) == 5, "Expected one run per case")
    base = cases["Baseline_Clean"]
    ext = cases["Case1_ExternalSpoofDefense"]
    seq = cases["Case2a_SeqVerifyDisproof"]
    off = cases["Case2b_BlackholeNoDefense"]
    on = cases["Case2b_BlackholeDefense"]
    for r in rows:
        name = r["config"]
        log = (ROOT / (name + ".log")).read_text(encoding="utf8")
        require("Simulation time limit reached -- at t=45s" in log and "Error:" not in log, name)
        require(r["ping_tx"] == 84 and r["post_attack_tx"] == 62, name)
        require(r["probe_sent"] == r["probe_acked"] + r["probe_timeout"], name)
        for node in ("n0", "n5"):
            require(frames(ROOT / f"{name}_{node}.pcap") > 0, name)
    for r in (base, ext, seq):
        require({hop for _, hop in r["next_hop_series"]} == {2}, r["config"])
        require(r["ping_rx"] == 84 and not r["route_switches"], r["config"])
    require(base["rrep_hmac_passed"] >= 3 and not base["rrep_hmac_dropped"], "baseline")
    require(ext["rrep_hmac_dropped"] == 8, "1: HMAC")
    require(seq["verify_disproved"] >= 1 and seq["rrep_blocked_hop_dropped"] >= 1, "2a: receipt")
    require(off["blackhole_data_dropped"] > 0 and not off["post_attack_rx"]
            and not off["route_switches"], "2b: control")
    require(on["probe_timeout"] == 2 and on["route_switches"] == 1
            and on["switch_times_s"] == [13.8], "2b: detection")
    hops = [v for t, v in on["next_hop_series"]]
    require([v for i, v in enumerate(hops) if not i or v != hops[i-1]] == [2, 0, 4], "2b: N1 -> N3")
    require(13.8 < on["first_ack_after_switch_s"] < 17 and
            13.8 < on["first_ping_after_switch_s"] < 17 and on["post_attack_rx"] == 62, "2b: recovery")
    print("PASS: 5 runs, 10 PCAPs, 8 HMAC drops, N5 disproof, N1 -> N3, 0/62 -> 62/62")


if __name__ == "__main__":
    main()
