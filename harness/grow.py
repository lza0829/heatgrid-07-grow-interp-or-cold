# -*- coding: utf-8 -*-
"""07-grow-interp-or-cold 控制面适配。

把「加圈新生带」这件事接进观测栈：

* ``catalog_view``  —— 场次尺寸页：逐笔 grow_* 夹具记下的加宽后新宽高、
  钉死的基底尺寸、旧场落点与新生带格数，并标明当前权威听边；
* ``authority_view`` —— 读 ``harness/policies/grow_authority.txt`` 的当前听边；
* ``run_matrix``    —— 调 ``scripts/run_grow_matrix.sh`` 跑求解器 +
  ``scripts/grow_check.py`` 形态巡检，解析摘要与逐场 JSON 结论。

本模块只用标准库；所有重活仍在 C++ 求解器与 scripts/ 巡检脚本里，
harness 只做装载、编排与结论整理。
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

POLICY_REL = Path("harness") / "policies" / "grow_authority.txt"
MATRIX_REL = Path("scripts") / "run_grow_matrix.sh"
CHECK_REL = Path("scripts") / "grow_check.py"
FIX_REL = Path("data") / "fixtures"
RUN_GROW_REL = Path("data") / "runs" / "grow"
SUMMARY_REL = Path("data") / "runs" / "grow_matrix_summary.txt"

# 与 scripts/grow_check.py、solver/src/grid_resize.cpp 同一套听边令牌。
_INHERIT_WORDS = ("grow_inherit", "inherit", "interp", "seep", "nonzero", "继承", "非零", "渗出", "带温")
_COLD_WORDS = ("grow_cold", "cold", "zero", "冷零", "全零")

AUTH_CN = {"inherit": "带温继承", "cold": "整带冷零"}
AUTH_TOKEN = {"inherit": "grow_inherit", "cold": "grow_cold"}


def resolve_root() -> Path:
    """HEATGRID_ROOT 优先；未设时按本文件位置回退（/workspace 或 /app 均可）。"""
    env = os.environ.get("HEATGRID_ROOT")
    if env and Path(env).exists():
        return Path(env)
    here = Path(__file__).resolve().parents[1]
    if (here / "solver").is_dir() and (here / FIX_REL).is_dir():
        return here
    return Path("/app")


ROOT = resolve_root()
FIX = ROOT / FIX_REL
POLICY = ROOT / POLICY_REL
MATRIX_SCRIPT = ROOT / MATRIX_REL
CHECK_SCRIPT = ROOT / CHECK_REL
RUN_GROW = ROOT / RUN_GROW_REL
SUMMARY = ROOT / SUMMARY_REL


def parse_kv(path: Path) -> dict[str, str]:
    kv: dict[str, str] = {}
    if not path.exists():
        return kv
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            kv[parts[0]] = parts[1]
    return kv


def _as_int(kv: dict[str, str], key: str, default: int = 0) -> int:
    try:
        return int(kv.get(key, str(default)))
    except (TypeError, ValueError):
        return default


def token_to_mode(token: str) -> str | None:
    t = token.strip().lower().replace("-", "_").replace(" ", "_").replace(".", "_")
    for w in _COLD_WORDS:
        if w in t or w in token:
            return "cold"
    for w in _INHERIT_WORDS:
        if w in t or w in token:
            return "inherit"
    return None


def read_authority() -> str:
    """当前权威听边。环境覆盖 > 权威文件 > 规格 > 默认继承；每次调用重读盘。"""
    env_mode = os.environ.get("HEATGRID_GROW_MODE") or os.environ.get("GROW_MODE")
    if env_mode:
        m = token_to_mode(env_mode)
        if m:
            return m
    candidates = [
        Path(os.environ["HEATGRID_GROW_AUTHORITY"])
        if os.environ.get("HEATGRID_GROW_AUTHORITY") else None,
        POLICY,
        ROOT / "harness" / "policies" / "grow_authority",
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
                m = token_to_mode(tok)
                if m:
                    return m
        m = token_to_mode(cand.name)
        if m:
            return m
    return "inherit"


def build_plan(kv: dict[str, str]) -> dict[str, int]:
    """与 grow_check.build_plan / C++ make_grow_plan 同几何。"""
    nx = _as_int(kv, "nx", 32)
    ny = _as_int(kv, "ny", 32)
    ring = _as_int(kv, "grow_ring", _as_int(kv, "rings", _as_int(kv, "pad", 0)))
    add_x = _as_int(kv, "grow_add_x", _as_int(kv, "grow_wx", _as_int(kv, "add_nx", 0)))
    add_y = _as_int(kv, "grow_add_y", _as_int(kv, "grow_hy", _as_int(kv, "add_ny", 0)))
    target_nx = _as_int(kv, "grow_nx", _as_int(kv, "new_nx", 0))
    target_ny = _as_int(kv, "grow_ny", _as_int(kv, "new_ny", 0))
    base_nx = _as_int(kv, "base_nx", _as_int(kv, "old_nx", _as_int(kv, "grow_from_nx", 0)))
    base_ny = _as_int(kv, "base_ny", _as_int(kv, "old_ny", _as_int(kv, "grow_from_ny", 0)))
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
    ox = _as_int(kv, "grow_ox", -1)
    oy = _as_int(kv, "grow_oy", -1)
    if ox < 0:
        ox = ring if ring > 0 else 0
    if oy < 0:
        oy = ring if ring > 0 else 0
    return {
        "new_nx": nx, "new_ny": ny, "base_nx": base_nx, "base_ny": base_ny,
        "offset_x": ox, "offset_y": oy, "ring": ring,
        "add_x": add_x, "add_y": add_y,
        "band_cells": nx * ny - base_nx * base_ny,
    }


def discover() -> list[dict[str, Any]]:
    """发现全部 grow_* 加圈夹具（显式三笔优先，其余按名排序补入）。"""
    if not FIX.is_dir():
        return []
    names: list[str] = []
    for preferred in ("grow_one", "grow_two", "grow_hw"):
        if (FIX / preferred / "grid_spec.txt").is_file() and preferred not in names:
            names.append(preferred)
    for d in sorted(FIX.glob("grow_*")):
        if d.is_dir() and (d / "grid_spec.txt").is_file() and d.name not in names:
            names.append(d.name)
    out: list[dict[str, Any]] = []
    for name in names:
        d = FIX / name
        kv = parse_kv(d / "grid_spec.txt")
        plan = build_plan(kv)
        out.append({
            "name": name,
            "dir": str(d),
            "plan": plan,
            "spec_mode": token_to_mode(kv.get("grow_mode", "")) if kv.get("grow_mode") else None,
            "ref_inherit": (d / "reference_inherit.csv").exists(),
            "ref_cold": (d / "reference_cold.csv").exists(),
            "ref_default": (d / "reference.csv").exists(),
        })
    return out


def authority_view() -> dict[str, Any]:
    mode = read_authority()
    return {
        "title": "加圈权威听边",
        "summary": f"当前权威：{AUTH_TOKEN[mode]}（{AUTH_CN[mode]}）",
        "lines": [
            f"authority {AUTH_TOKEN[mode]} = {AUTH_CN[mode]}",
            f"开关文件：{POLICY}",
            "优先级：命令行第 8 参 > HEATGRID_GROW_MODE/GROW_MODE > 权威文件 > 规格 grow_mode > 默认继承",
            "权威对调后新进程立即重读；一圈/两圈/加高+加宽各笔必须同一边。",
        ],
        "ok": True,
        "mode": mode,
        "token": AUTH_TOKEN[mode],
    }


def policy_template(mode: str) -> str:
    cn = AUTH_CN[mode]
    other = "grow_cold" if mode == "inherit" else "grow_inherit"
    other_cn = AUTH_CN["cold" if mode == "inherit" else "inherit"]
    return (
        "# 热格 · 加圈新生带权威听边（topic 07-grow）\n"
        "# ------------------------------------------------------------------\n"
        "# 这是「加圈后新生带听哪边」的唯一权威开关。权威对调时，只改下面\n"
        "# `authority` 行的令牌（或用 scripts/grow_authority.sh /\n"
        "# POST /api/grow/authority）并重跑场次；求解器每次进程启动都重新读盘，\n"
        "# 冷启（新进程/新容器）后尺寸与截面仍贴本文件记下的听边。\n"
        "#\n"
        "#   grow_inherit  带温继承（interp / edge-seep）：\n"
        "#                 新生带截面不得整带为零，必须呈现从旧场边缘渗出的\n"
        "#                 非零分布；一圈、两圈、加高+加宽各样本同一听边。\n"
        "#   grow_cold     整带冷零（cold-zero）：\n"
        "#                 新生带必须逐格全零，不得出现旧场内点温度。\n"
        "#\n"
        "# 也接受别名：inherit / interp / nonzero / 非零 / 继承 与\n"
        "#             cold / zero / 全零 / 冷零。\n"
        "# 运行期覆盖优先级：命令行第 8 参 > 环境 HEATGRID_GROW_MODE > 本文件。\n"
        f"# 当前对调档参考：{other}（{other_cn}）；本文件现为 {AUTH_TOKEN[mode]}（{cn}）。\n"
        f"authority {AUTH_TOKEN[mode]}\n"
    )


def set_authority(mode: str) -> dict[str, Any]:
    """把权威开关对调到 inherit/cold（幂等重写 grow_authority.txt）。

    与 scripts/grow_authority.sh 写同一文件、同一令牌行；求解器与
    grow_check.py 下次读盘即生效，冷启进程同样贴新听边。
    """
    m = token_to_mode(mode)
    if m not in AUTH_TOKEN:
        raise ValueError(f"unknown grow authority mode: {mode!r}")
    POLICY.parent.mkdir(parents=True, exist_ok=True)
    tmp = POLICY.with_suffix(".txt.tmp")
    tmp.write_text(policy_template(m), encoding="utf-8")
    os.replace(tmp, POLICY)
    view = authority_view()
    view["changed"] = True
    return view


def catalog_view() -> dict[str, Any]:
    """场次尺寸页的加圈分区：新宽高必须能解释新生带边界。"""
    sessions = discover()
    authority = read_authority()
    lines = [
        f"权威听边：{AUTH_TOKEN[authority]}（{AUTH_CN[authority]}）—— 全部加圈场次同一边",
    ]
    rows: list[list[str]] = []
    for s in sessions:
        p = s["plan"]
        if p["ring"] > 0:
            geom = f"四边各加 {p['ring']} 圈（新增 {p['add_x']}×{p['add_y']}）"
        else:
            geom = f"宽 +{p['add_x']} 列、高 +{p['add_y']} 行"
        lines.append(
            f"{s['name']}：尺寸页 {p['new_nx']}×{p['new_ny']}（加宽后新宽高）；"
            f"基底钉死 {p['base_nx']}×{p['base_ny']}，旧场落点 offset({p['offset_x']},{p['offset_y']})；"
            f"{geom}；新生带 {p['band_cells']} 格，边界即新格网外缘"
        )
        rows.append([
            s["name"],
            f"{p['base_nx']}×{p['base_ny']}",
            f"{p['new_nx']}×{p['new_ny']}",
            f"({p['offset_x']},{p['offset_y']})",
            str(p["band_cells"]),
            "有" if s["ref_inherit"] else "缺",
            "有" if s["ref_cold"] else "缺",
        ])
    if not sessions:
        lines.append("未发现 grow_* 加圈夹具")
    missing_refs = [
        s["name"] for s in sessions
        if not (s["ref_inherit"] and s["ref_cold"] and s["ref_default"])
    ]
    ok = bool(sessions) and not missing_refs
    if missing_refs:
        lines.append("缺档参考：" + ", ".join(missing_refs))
    return {
        "title": "加圈场次尺寸页",
        "summary": (
            f"{len(sessions)} 笔加圈场次，尺寸页均记加宽后新宽高；"
            f"当前听边 {AUTH_CN[authority]}"
        ),
        "lines": lines,
        "ok": ok,
        "table": {
            "headers": ["加圈场次", "基底(钉死)", "尺寸页新宽×高", "旧场落点", "新生带格数",
                        "继承参考", "冷零参考"],
            "rows": rows,
        },
        "authority": authority,
        "sessions": sessions,
    }


def _parse_summary(text: str) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln.startswith("name="):
            continue
        rec: dict[str, Any] = {}
        for part in ln.split():
            if "=" in part:
                k, v = part.split("=", 1)
                rec[k] = v
        if rec:
            runs.append(rec)
    return runs


def _load_verdict(name: str, mode: str) -> dict[str, Any] | None:
    jp = RUN_GROW / f"{name}_{mode}.json"
    if not jp.exists():
        return None
    try:
        return json.loads(jp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def run_matrix(mode: str = "auto", timeout: int = 600) -> dict[str, Any]:
    """执行加圈矩阵脚本并整理成 UI 载荷。mode: auto|inherit|cold|both。"""
    mode = mode if mode in ("auto", "inherit", "cold", "both") else "auto"
    catalog = catalog_view()
    if not MATRIX_SCRIPT.exists():
        return {
            "title": "加圈新生带矩阵",
            "summary": "矩阵脚本缺失，无法巡检",
            "lines": [str(MATRIX_SCRIPT)],
            "ok": False,
        }
    proc = subprocess.run(
        ["bash", str(MATRIX_SCRIPT), mode],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    blob = (proc.stdout or "") + "\n" + (proc.stderr or "")
    summary_text = SUMMARY.read_text(encoding="utf-8") if SUMMARY.exists() else blob
    runs = _parse_summary(summary_text)
    if not runs:
        runs = _parse_summary(blob)

    table_rows: list[list[str]] = []
    enriched: list[dict[str, Any]] = []
    all_pass = proc.returncode == 0
    effective_authority = read_authority() if mode == "auto" else mode
    for rec in runs:
        name = rec.get("name", "?")
        m = rec.get("mode", "?")
        verdict = _load_verdict(name, m)
        band_ok = rec.get("BAND_OK", "0") == "1"
        solver_ok = rec.get("OK") == "1"
        row_pass = rec.get("verdict") == "1" and band_ok and solver_ok
        all_pass = all_pass and row_pass
        bmetrics = (verdict or {}).get("band") or {}
        table_rows.append([
            name,
            AUTH_CN.get(m, m),
            rec.get("OK", "?"),
            rec.get("MAX_ABS_ERR", "?"),
            "过关" if band_ok else "未过",
            "过关" if row_pass else "未过",
            (f"非零 {bmetrics.get('nonzero', '?')} / max {bmetrics.get('max_abs', 0):.3g}"
             if isinstance(bmetrics.get("max_abs"), (int, float)) else ""),
        ])
        enriched.append({**rec, "morphology": verdict})

    final_ok_line = next(
        (ln.strip() for ln in summary_text.splitlines() if "GROW_MATRIX_OK=" in ln),
        "",
    )
    if "GROW_MATRIX_OK=1" in final_ok_line:
        all_pass = True
    elif "GROW_MATRIX_OK=0" in final_ok_line:
        all_pass = False

    tail_lines = [ln for ln in summary_text.splitlines() if ln.strip()][-18:]
    if proc.stderr.strip():
        tail_lines.extend(ln for ln in proc.stderr.splitlines() if ln.strip())[-4:]

    ran_modes = ["inherit", "cold"] if mode == "both" else [
        read_authority() if mode == "auto" else mode
    ]
    mode_desc = "、".join(AUTH_CN.get(m, m) for m in ran_modes)
    ok = bool(all_pass and catalog["ok"])
    return {
        "title": "加圈新生带矩阵",
        "summary": (
            f"加圈矩阵（{mode}，听边：{mode_desc}）"
            f"{'全部贴边过关' if ok else '存在对不上的新生带档位'}"
        ),
        "lines": tail_lines or ["矩阵无摘要输出"],
        "table": {
            "headers": ["场次", "听边", "求解OK", "最大绝对误差", "形态巡检", "判定", "新生带度量"],
            "rows": table_rows,
        },
        "ok": ok,
        "report": (
            "三笔加圈场次（一圈/两圈/加高+加宽）均按同一权威听边生成新生带："
            "继承档为旧场边缘渗出的非零变分布，冷零档逐格全零；求解对Mode匹配参考帽内通过。"
            if ok else
            "有加圈场次未贴当前听边或帽内对照未过；请检查权威文件、参考档与几何规格。"
        ),
        "authority": effective_authority,
        "mode": mode,
        "runs": enriched,
        "script_rc": proc.returncode,
    }


def grow_view(mode: str = "auto") -> dict[str, Any]:
    """供 /api/grow 与通关并表调用的统一入口。"""
    return run_matrix(mode)
