#!/usr/bin/env bash
set -euo pipefail
# 加圈新生带矩阵：对每个 grow_* 场次按指定听边跑求解器 + 形态巡检。
# 用法: run_grow_matrix.sh [auto|inherit|cold|both]
#   auto   读 harness/policies/grow_authority.txt 当前权威（默认；走权威文件通道）
#   both   继承/冷零两档各跑一遍（用于权威对调互证与自检）
# 产物: data/runs/grow/<name>_<mode>.csv(.stdout/.json) 与
#       data/runs/grow_matrix_summary.txt
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${HEATGRID_BIN:-$ROOT/build/normal/heat_solve}"
MODE="${1:-auto}"
OUTDIR="$ROOT/data/runs/grow"
SUMMARY="$ROOT/data/runs/grow_matrix_summary.txt"
mkdir -p "$OUTDIR"
: > "$SUMMARY"

if [[ ! -x "$BIN" ]]; then
  echo "GROW_MATRIX_OK=0 reason=missing_binary $BIN" | tee -a "$SUMMARY"
  exit 2
fi

# 场次清单：显式三笔 + 任何额外 grow_* 夹具（如别名样本）。
DIRS=()
for d in "$ROOT"/data/fixtures/grow_one "$ROOT"/data/fixtures/grow_two "$ROOT"/data/fixtures/grow_hw; do
  [[ -d "$d" && -f "$d/grid_spec.txt" ]] && DIRS+=("$d")
done
for d in "$ROOT"/data/fixtures/grow_*; do
  [[ -d "$d" && -f "$d/grid_spec.txt" ]] || continue
  seen=0
  for x in "${DIRS[@]:-}"; do [[ "$x" == "$d" ]] && seen=1 && break; done
  [[ $seen -eq 0 ]] && DIRS+=("$d")
done

case "$MODE" in
  auto)   MODES=("$(python3 -I "$ROOT/scripts/grow_check.py" --authority)") ;;
  inherit) MODES=("inherit") ;;
  cold)   MODES=("cold") ;;
  both)   MODES=("inherit" "cold") ;;
  *) echo "usage: $0 [auto|inherit|cold|both]" >&2; exit 2 ;;
esac

overall=0
for d in "${DIRS[@]}"; do
  name="$(basename "$d")"
  cap="$(tr -d '[:space:]' < "$d/err_cap.txt" 2>/dev/null || echo 0.001)"
  for m in "${MODES[@]}"; do
    ref="$d/reference_${m}.csv"
    [[ -f "$ref" ]] || ref="$d/reference.csv"
    out="$OUTDIR/${name}_${m}.csv"
    stdout="$OUTDIR/${name}_${m}.stdout"
    verdict="$OUTDIR/${name}_${m}.json"
    # auto 走权威文件：不传第 8 参，由求解器自己读 grow_authority.txt；
    # 显式档位则用第 8 参覆盖，便于两档互证。
    set +e
    if [[ "$MODE" == "auto" ]]; then
      "$BIN" "$d/grid_spec.txt" "$d/boundary.txt" "$d/sources.txt" \
        "$ref" "$out" "$cap" >"$stdout" 2>&1
      rc=$?
      python3 -I "$ROOT/scripts/grow_check.py" --fixture "$d" --out "$out" \
        --mode auto --json "$verdict" >"$OUTDIR/${name}_${m}.check" 2>&1
      crc=$?
    else
      "$BIN" "$d/grid_spec.txt" "$d/boundary.txt" "$d/sources.txt" \
        "$ref" "$out" "$cap" "$m" >"$stdout" 2>&1
      rc=$?
      python3 -I "$ROOT/scripts/grow_check.py" --fixture "$d" --out "$out" \
        --mode "$m" --json "$verdict" >"$OUTDIR/${name}_${m}.check" 2>&1
      crc=$?
    fi
    set -e
    ok_flag="$(grep -E '^OK=' "$stdout" | tail -1 | cut -d= -f2 || true)"
    max_err="$(grep -E '^MAX_ABS_ERR=' "$stdout" | tail -1 | cut -d= -f2 || true)"
    band_ok="$(grep -E '^GROW_BAND_OK=' "$OUTDIR/${name}_${m}.check" | tail -1 | cut -d= -f2 || echo 0)"
    pass=1
    [[ "$rc" == "0" || "$rc" == "1" ]] || pass=0
    [[ "$ok_flag" == "1" ]] || pass=0
    [[ "$band_ok" == "1" && "$crc" == "0" ]] || pass=0
    [[ $pass -eq 1 ]] || overall=1
    line="name=$name mode=$m solver_rc=$rc OK=$ok_flag MAX_ABS_ERR=$max_err BAND_OK=$band_ok verdict=$pass"
    echo "$line" | tee -a "$SUMMARY"
    grep -E '^(BAND|SEG|REASON|SIZE_PAGE)' "$OUTDIR/${name}_${m}.check" >> "$SUMMARY" || true
  done
done

if [[ $overall -eq 0 ]]; then
  echo "GROW_MATRIX_OK=1 mode=$MODE fixtures=${#DIRS[@]}" | tee -a "$SUMMARY"
else
  echo "GROW_MATRIX_OK=0 mode=$MODE" | tee -a "$SUMMARY"
fi
exit $overall
