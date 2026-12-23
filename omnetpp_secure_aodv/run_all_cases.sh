#!/usr/bin/env bash
set -euo pipefail

# One-click build & batch run for OMNeT++ 6.2.0 / INET 4.5.4 (all 5 configs).
# Usage:
#   source /path/to/omnetpp-6.2.0/setenv
#   ./run_all_cases.sh [INET_ROOT]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INET_ROOT="${1:-${INET_ROOT:-$SCRIPT_DIR/../../inet4.5}}"
if [[ ! -d "$INET_ROOT/src" ]]; then
  echo "[ERROR] INET_ROOT not found at: $INET_ROOT"
  echo "Usage: $0 /path/to/inet4.5"
  exit 1
fi
INET_ROOT="$(cd "$INET_ROOT" && pwd)"

NCPU="$(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 4)"
echo "[1/4] Building omnetpp_secure_aodv with INET_ROOT=$INET_ROOT (jobs=$NCPU)..."
cd "$SCRIPT_DIR"
make INET_ROOT="$INET_ROOT" makefiles
make INET_ROOT="$INET_ROOT" -j"$NCPU"

# Locate compiled binary (opp_makemake names it after src/ directory by default)
BIN=""
for cand in \
  "$SCRIPT_DIR/src/out/gcc-release/src/src" \
  "$SCRIPT_DIR/src/out/clang-release/src/src" \
  "$SCRIPT_DIR/src/out/gcc-release/src/omnetpp_secure_aodv" \
  "$SCRIPT_DIR/src/out/clang-release/src/omnetpp_secure_aodv" \
  "$SCRIPT_DIR/src/src" \
  "$SCRIPT_DIR/src/omnetpp_secure_aodv"; do
  if [[ -x "$cand" ]]; then
    BIN="$cand"
    break
  fi
done

if [[ -z "$BIN" ]]; then
  echo "[ERROR] Could not locate compiled binary under $SCRIPT_DIR/src/"
  ls -la "$SCRIPT_DIR/src" "$SCRIPT_DIR/src/out" 2>/dev/null || true
  exit 1
fi
echo "      Using binary: $BIN"

mkdir -p "$SCRIPT_DIR/simulations/results"
cd "$SCRIPT_DIR/simulations"
NED_PATH="$SCRIPT_DIR:$SCRIPT_DIR/src:$INET_ROOT/src"

CONFIGS=(
  "Baseline_Clean"
  "Case1_ExternalSpoofDefense"
  "Case2a_SeqVerifyDisproof"
  "Case2b_BlackholeNoDefense"
  "Case2b_BlackholeDefense"
)

echo "[2/4] Verifying 6+1 topology geometry..."
python3 "$SCRIPT_DIR/scripts/verify_topology_geometry.py"

echo "[3/4] Running 5 simulation configs in Cmdenv..."
for cfg in "${CONFIGS[@]}"; do
  echo "  -> Running $cfg ..."
  "$BIN" -u Cmdenv -c "$cfg" -n "$NED_PATH" -l "$INET_ROOT/src/INET" omnetpp.ini \
    > "results/${cfg}.log" 2>&1
  echo "     OK (log: simulations/results/${cfg}.log)"
done

echo "[4/4] Analyzing .sca/.vec results and writing omnet_summary.json..."
python3 "$SCRIPT_DIR/scripts/analyze_omnet_results.py" --results-dir results

echo "Done! All outputs are in: $SCRIPT_DIR/simulations/results/"
