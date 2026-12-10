#!/usr/bin/env bash
set -euo pipefail
# 多夹具访存巡检矩阵
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/build/asan/heat_solve"
LOG="$ROOT/data/runs/asan_matrix.log"
mkdir -p "$ROOT/data/runs"
: > "$LOG"
for d in "$ROOT/data/fixtures"/slot_* "$ROOT/data/fixtures"/oob_* "$ROOT/data/fixtures"/midrst_*; do
  [[ -d "$d" ]] || continue
  [[ -f "$d/reference.csv" ]] || continue
  echo "=== $(basename "$d") ===" >>"$LOG"
  set +e
  ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 \
    "$BIN" "$d/grid_spec.txt" "$d/boundary.txt" "$d/sources.txt" \
    "$d/reference.csv" "$ROOT/data/runs/asan_$(basename "$d").csv" \
    "$(tr -d '[:space:]' < "$d/err_cap.txt")" >>"$LOG" 2>&1
  echo "code=$?" >>"$LOG"
  set -e
done

# 07-grow：加圈路径（grid_resize）必须在 ASAN 下两档听边都跑过，
# 且对照与档位匹配的参考（inherit/cold），输出到独立 ASAN 产物。
for d in "$ROOT/data/fixtures"/grow_*; do
  [[ -d "$d" ]] || continue
  [[ -f "$d/grid_spec.txt" ]] || continue
  cap="$(tr -d '[:space:]' < "$d/err_cap.txt" 2>/dev/null || echo 0.001)"
  for m in inherit cold; do
    ref="$d/reference_${m}.csv"
    [[ -f "$ref" ]] || ref="$d/reference.csv"
    echo "=== $(basename "$d") [grow:$m] ===" >>"$LOG"
    set +e
    ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 \
      "$BIN" "$d/grid_spec.txt" "$d/boundary.txt" "$d/sources.txt" \
      "$ref" "$ROOT/data/runs/asan_$(basename "$d")_${m}.csv" "$cap" "$m" >>"$LOG" 2>&1
    echo "code=$?" >>"$LOG"
    set -e
  done
done

if grep -Eiq "ERROR: AddressSanitizer|heap-buffer-overflow|use-after-free" "$LOG"; then
  echo "ASAN_MATRIX_CLEAN=0"; exit 1
fi
echo "ASAN_MATRIX_CLEAN=1"
