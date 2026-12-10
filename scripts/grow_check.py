#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""加圈新生带形态巡检（topic 07-grow）。

只读夹具规格与求解器输出 CSV，按 grid_spec 里的加圈几何复算新生带集合，
再按所选听边裁定形态：

  inherit（带温继承）：新生带不得整带为零，须有非零且沿带变化的渗出分布；
  cold（整带冷零）  ：新生带逐格为 0，不得出现旧场温度。

退出码 0 = 形态贴听边；1 = 对不上。可选 --json 写出机器可读结论。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

INHERIT_TOKENS = {
    "grow_inherit", "inherit", "interp", "interpolate", "edge_seep", "seep",
    "keep", "nonzero", "non_zero", "nz",
}
COLD_TOKENS = {"grow_cold", "cold", "zero", "zeros", "all_zero", "cold_zero", "wipe", "clear"}


def parse_kv(path: Path) -> dict[str, str]:
    kv: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            kv[parts[0]] = parts[1]
    return kv


def as_int(kv: dict[str, str], key: str, default: int = 0) -> int:
    try:
        return int(kv.get(key, str(default)))
    except (TypeError, ValueError):
        return default


def token_mode(token: str) -> str | None:
    t = token.strip().lower().replace("-", "_").replace(" ", "_").replace(".", "_")
    if t in INHERIT_TOKENS or "inherit" in t or "interp" in t or "nonzero" in t:
        return "inherit"
    if t in COLD_TOKENS or "cold" in t or "zero" in t:
        return "cold"
    if any(ch in token for ch in ("继承", "非零", "渗出", "带温")):
        return "inherit"
    if any(ch in token for ch in ("冷零", "全零")):
        return "cold"
    return None


def resolve_authority(fixture: Path | None = None) -> str:
    import os

    env_mode = os.environ.get("HEATGRID_GROW_MODE") or os.environ.get("GROW_MODE")
    if env_mode:
        m = token_mode(env_mode)
        if m:
            return m
    root = Path(__file__).resolve().parents[1]
    candidates = [
        Path(os.environ["HEATGRID_GROW_AUTHORITY"]) if os.environ.get("HEATGRID_GROW_AUTHORITY") else None,
        root / "harness" / "policies" / "grow_authority.txt",
        root / "harness" / "policies" / "grow_authority",
        Path("/app/harness/policies/grow_authority.txt"),
    ]
    for cand in candidates:
        if cand is None or not cand.exists():
            continue
        try:
            text = cand.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            for tok in line.split("#", 1)[0].split():
                m = token_mode(tok)
                if m:
                    return m
        m = token_mode(cand.name)
        if m:
            return m
    if fixture is not None:
        kv = parse_kv(fixture / "grid_spec.txt")
        if "grow_mode" in kv:
            m = token_mode(kv["grow_mode"])
            if m:
                return m
    return "inherit"


def build_plan(kv: dict[str, str]) -> dict:
    nx = as_int(kv, "nx", 32)
    ny = as_int(kv, "ny", 32)
    ring = as_int(kv, "grow_ring", as_int(kv, "rings", as_int(kv, "pad", 0)))
    add_x = as_int(kv, "grow_add_x", as_int(kv, "grow_wx", as_int(kv, "add_nx", 0)))
    add_y = as_int(kv, "grow_add_y", as_int(kv, "grow_hy", as_int(kv, "add_ny", 0)))
    target_nx = as_int(kv, "grow_nx", as_int(kv, "new_nx", 0))
    target_ny = as_int(kv, "grow_ny", as_int(kv, "new_ny", 0))
    base_nx = as_int(kv, "base_nx", as_int(kv, "old_nx", as_int(kv, "grow_from_nx", 0)))
    base_ny = as_int(kv, "base_ny", as_int(kv, "old_ny", as_int(kv, "grow_from_ny", 0)))
    if target_nx > 0 and target_nx != nx:
        if base_nx <= 0:
            base_nx = nx
        nx = target_nx
    if target_ny > 0 and target_ny != ny:
        if base_ny <= 0:
            base_ny = ny
        ny = target_ny
    if ring > 0:
        add_x, add_y = 2 * ring, 2 * ring
    if base_nx <= 0:
        base_nx = nx - add_x
    if base_ny <= 0:
        base_ny = ny - add_y
    ox = as_int(kv, "grow_ox", -1)
    oy = as_int(kv, "grow_oy", -1)
    if ox < 0:
        ox = ring if ring > 0 else 0
    if oy < 0:
        oy = ring if ring > 0 else 0
    return {
        "new_nx": nx, "new_ny": ny, "base_nx": base_nx, "base_ny": base_ny,
        "offset_x": ox, "offset_y": oy, "ring": ring, "add_x": add_x, "add_y": add_y,
    }


def read_field(path: Path) -> list[list[float]]:
    rows: list[list[float]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        rows.append([float(x) for x in line.split(",")])
    return rows


def band_cells(plan: dict) -> list[tuple[int, int]]:
    nx, ny = plan["new_nx"], plan["new_ny"]
    ox, oy = plan["offset_x"], plan["offset_y"]
    bx, by = plan["base_nx"], plan["base_ny"]
    cells = []
    for j in range(ny):
        for i in range(nx):
            inside = oy <= j < oy + by and ox <= i < ox + bx
            if not inside:
                cells.append((i, j))
    return cells


def strip_metrics(f: list[list[float]], cells: list[tuple[int, int]]) -> dict:
    vals = [f[j][i] for i, j in cells]
    if not vals:
        return {"count": 0, "max_abs": 0.0, "mean_abs": 0.0, "nonzero": 0,
                "distinct": 0, "distinct_nonzero": 0, "std": 0.0}
    n = len(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / n
    rounded = {round(v, 6) for v in vals if abs(v) > 1e-9}
    return {
        "count": n,
        "max_abs": max(abs(v) for v in vals),
        "mean_abs": sum(abs(v) for v in vals) / n,
        "nonzero": sum(1 for v in vals if abs(v) > 1e-9),
        "distinct_nonzero": len(rounded),
        "std": var ** 0.5,
    }


def strip_segments(f: list[list[float]], plan: dict) -> dict[str, dict]:
    nx, ny = plan["new_nx"], plan["new_ny"]
    ox, oy = plan["offset_x"], plan["offset_y"]
    bx, by = plan["base_nx"], plan["base_ny"]
    segs: dict[str, list[tuple[int, int]]] = {
        "west": [(i, j) for j in range(ny) for i in range(0, max(ox, 0))],
        "east": [(i, j) for j in range(ny) for i in range(ox + bx, nx)],
        "south": [(i, j) for i in range(nx) for j in range(0, max(oy, 0))],
        "north": [(i, j) for i in range(nx) for j in range(oy + by, ny)],
    }
    return {name: strip_metrics(f, cells) for name, cells in segs.items()}


def evaluate(fixture: Path, out_csv: Path, mode: str) -> dict:
    kv = parse_kv(fixture / "grid_spec.txt")
    plan = build_plan(kv)
    field = read_field(out_csv)
    got_ny, got_nx = len(field), max((len(r) for r in field), default=0)
    dims_ok = got_nx == plan["new_nx"] and got_ny == plan["new_ny"]
    cells = band_cells(plan)
    metrics = strip_metrics(field, cells) if dims_ok else {}
    segments = strip_segments(field, plan) if dims_ok else {}

    reasons: list[str] = []
    ok = dims_ok
    if not dims_ok:
        reasons.append(f"输出尺寸 {got_nx}x{got_ny} 与尺寸页新宽高 "
                       f"{plan['new_nx']}x{plan['new_ny']} 不一致")
    if ok:
        if mode == "cold":
            if metrics["max_abs"] > 1e-6:
                ok = False
                reasons.append(f"冷零档新生带仍有温度：max|v|={metrics['max_abs']:.6g}")
        else:
            if metrics["max_abs"] <= 1e-6:
                ok = False
                reasons.append("继承档新生带整带为零，未见旧场渗出分布")
            elif metrics["nonzero"] <= 0:
                ok = False
                reasons.append("继承档新生带无非零格")
            elif metrics["distinct_nonzero"] < 2 and metrics["std"] <= 1e-9:
                ok = False
                reasons.append("继承档新生带只有单一常数，不构成渗出分布")
            # 至少一条新生带边段自身带变化（渗出分布的截面证据）
            varied = any(
                s["distinct_nonzero"] >= 2 or s["std"] > 1e-6
                for s in segments.values()
            )
            if not varied:
                ok = False
                reasons.append("新生带各截面均无沿带变化，贴不上「渗出分布」")

    return {
        "ok": ok,
        "mode": mode,
        "dims_ok": dims_ok,
        "plan": plan,
        "output_dims": {"nx": got_nx, "ny": got_ny},
        "band": metrics,
        "segments": segments,
        "reasons": reasons,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="grow band morphology checker")
    ap.add_argument("--fixture", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--mode", choices=["inherit", "cold", "auto"], default="auto")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--authority", action="store_true", help="只打印当前权威听边")
    args = ap.parse_args(argv)

    if args.authority:
        print(resolve_authority(args.fixture))
        return 0

    if args.fixture is None or args.out is None:
        ap.error("--fixture and --out are required unless --authority")
    mode = args.mode if args.mode != "auto" else resolve_authority(args.fixture)
    verdict = evaluate(args.fixture, args.out, mode)

    p = verdict["plan"]
    print(f"FIXTURE={args.fixture.name} MODE={mode}")
    print(f"SIZE_PAGE new={p['new_nx']}x{p['new_ny']} base={p['base_nx']}x{p['base_ny']} "
          f"offset=({p['offset_x']},{p['offset_y']}) ring={p['ring']}")
    if verdict["dims_ok"]:
        b = verdict["band"]
        print(f"BAND cells={b['count']} nonzero={b['nonzero']} "
              f"max_abs={b['max_abs']:.9g} mean_abs={b['mean_abs']:.9g} "
              f"distinct={b['distinct_nonzero']} std={b['std']:.9g}")
        for name, s in verdict["segments"].items():
            print(f"SEG {name:<5} count={s['count']} nonzero={s['nonzero']} "
                  f"max_abs={s['max_abs']:.9g} distinct={s['distinct_nonzero']}")
    for r in verdict["reasons"]:
        print(f"REASON={r}")
    print(f"GROW_BAND_OK={1 if verdict['ok'] else 0}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if verdict["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
