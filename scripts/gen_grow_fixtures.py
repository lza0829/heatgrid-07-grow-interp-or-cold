# -*- coding: utf-8 -*-
"""Generate the 07-grow (grid widening) fixtures and their mode references.

For every grow sample the pinned BASE grid (16x16, the original skeleton
recipe) is advanced with the same FTCS order as solver/src/main_solve.cpp +
stepper.cpp + boundary.cpp, and only then is the field widened by the resize
stage.  Three samples share one base discipline and one authority axis:

  grow_one : 加宽一圈   16x16 -> 18x18 (ring 1, offset 1,1)
  grow_two : 加宽两圈   16x16 -> 20x20 (ring 2, offset 2,2)
  grow_hw  : 加高一圈且另加宽一圈 16x16 -> 17x17
             (add 1 column on the west + 1 row on the south; offset 1,1)

Writes reference.csv (default authority = grow_inherit) plus
reference_inherit.csv / reference_cold.csv so the cap check is genuine under
either authority swap.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "data" / "fixtures"

ALPHA = 0.2
DT = 0.1
STEPS = 20
BASE_NX = BASE_NY = 16

BOUNDARY_TXT = (
    "# edge mode value\n"
    "west fixed 1.0\n"
    "east fixed 0.0\n"
    "south insulate 0.0\n"
    "north insulate 0.0\n"
)
SOURCES_TXT = "# i j power name\n# 加圈场次不设点热源：新生带信号来自西壁定温场的旧场渗出\n"
ERR_CAP_TXT = "0.001\n"

README_TMPL = """fixture slot {name}: 07-grow 加圈新生带场次
================================================
基底（从头钉死、从不加圈的推进纪律）：{base}，alpha={alpha} dt={dt} steps={steps}，
边壁 west fixed 1.0 / east fixed 0.0 / south,north insulate，无点热源。

加圈几何（grid_spec.txt 键即契约，场次尺寸页记下的是「加宽后」新宽高）：
  {geometry}

新生带听边由权威文件 harness/policies/grow_authority.txt 决定：
  grow_inherit = 带温继承：新生带按旧场最近边缘剖面钳制外插，
                 截面呈从旧场渗出的非零分布（reference_inherit.csv）；
  grow_cold    = 整带冷零：新生带逐格为 0（reference_cold.csv）。
reference.csv 默认与当前权威（grow_inherit）一致。
权威对调后用 scripts/run_grow_matrix.sh 重跑，一圈/两圈/高+宽样本形态同步对调。
"""


def apply_boundary(f, nx, ny):
    for j in range(ny):
        f[j][0] = 1.0          # west fixed
        f[j][nx - 1] = 0.0    # east fixed
    for i in range(nx):
        f[0][i] = f[1][i]          # south insulate
        f[ny - 1][i] = f[ny - 2][i]  # north insulate


def step_explicit(cur, nx, ny):
    nxt = [row[:] for row in cur]
    rx = ALPHA * DT / (1.0 * 1.0)
    ry = ALPHA * DT / (1.0 * 1.0)
    for j in range(1, ny - 1):
        for i in range(1, nx - 1):
            c = cur[j][i]
            lap = rx * (cur[j][i + 1] - 2 * c + cur[j][i - 1]) + ry * (
                cur[j + 1][i] - 2 * c + cur[j - 1][i]
            )
            nxt[j][i] = c + lap
    for j in range(ny):
        nxt[j][0] = cur[j][0]
        nxt[j][nx - 1] = cur[j][nx - 1]
    for i in range(nx):
        nxt[0][i] = cur[0][i]
        nxt[ny - 1][i] = cur[ny - 1][i]
    return nxt


def run_base(nx: int, ny: int) -> list[list[float]]:
    cur = [[0.0 for _ in range(nx)] for _ in range(ny)]
    apply_boundary(cur, nx, ny)
    for _ in range(STEPS):
        cur = step_explicit(cur, nx, ny)
        apply_boundary(cur, nx, ny)
    return cur


def resize(cur, plan: dict, mode: str) -> list[list[float]]:
    bx, by = plan["base_nx"], plan["base_ny"]
    nx, ny = plan["new_nx"], plan["new_ny"]
    ox, oy = plan["offset_x"], plan["offset_y"]
    assert (cur.__len__()) == by and len(cur[0]) == bx
    out = [[0.0 for _ in range(nx)] for _ in range(ny)]
    for j in range(ny):
        for i in range(nx):
            inside = oy <= j < oy + by and ox <= i < ox + bx
            if inside:
                out[j][i] = cur[j - oy][i - ox]
            elif mode == "inherit":
                li = min(max(i - ox, 0), bx - 1)
                lj = min(max(j - oy, 0), by - 1)
                out[j][i] = cur[lj][li]
            else:
                out[j][i] = 0.0
    return out


def write_csv(path: Path, field) -> None:
    path.write_text(
        "\n".join(",".join(f"{v:.17g}" for v in row) for row in field) + "\n",
        encoding="utf-8",
    )


def write_spec(d: Path, spec_lines: list[str]) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / "grid_spec.txt").write_text("\n".join(spec_lines) + "\n", encoding="utf-8")
    (d / "boundary.txt").write_text(BOUNDARY_TXT, encoding="utf-8")
    (d / "sources.txt").write_text(SOURCES_TXT, encoding="utf-8")
    (d / "err_cap.txt").write_text(ERR_CAP_TXT, encoding="utf-8")


def build_sample(name: str, spec_lines: list[str], plan: dict, geometry_desc: str) -> None:
    d = FIX / name
    write_spec(d, spec_lines)
    base = run_base(plan["base_nx"], plan["base_ny"])
    inh = resize(base, plan, "inherit")
    cold = resize(base, plan, "cold")
    write_csv(d / "reference_inherit.csv", inh)
    write_csv(d / "reference_cold.csv", cold)
    write_csv(d / "reference.csv", inh)  # 默认权威 = grow_inherit
    (d / "README_SLOT.txt").write_text(
        README_TMPL.format(
            name=name,
            base=f'{plan["base_nx"]}x{plan["base_ny"]}',
            alpha=ALPHA,
            dt=DT,
            steps=STEPS,
            geometry=geometry_desc,
        ),
        encoding="utf-8",
    )
    print(f"wrote {name}: base {plan['base_nx']}x{plan['base_ny']} "
          f"-> new {plan['new_nx']}x{plan['new_ny']} off=({plan['offset_x']},{plan['offset_y']})")


def main() -> None:
    common = [
        f"dx 1.0",
        f"dy 1.0",
        f"alpha {ALPHA}",
        f"dt {DT}",
        f"steps {STEPS}",
    ]

    build_sample(
        "grow_one",
        [
            "# 07-grow/grow_one：推进中途加宽一圈（四边各一环）",
            "nx 18",
            "ny 18",
            *common,
            "grow_at 10",
            "grow_ring 1",
        ],
        {"base_nx": 16, "base_ny": 16, "new_nx": 18, "new_ny": 18, "offset_x": 1, "offset_y": 1},
        "nx/ny 记加宽后 18x18；grow_ring 1 => 基底 16x16，旧场落点 offset(1,1)，"
        "新生带为外圈厚度 1 的环（68 格），边界即新宽高外缘。",
    )

    build_sample(
        "grow_two",
        [
            "# 07-grow/grow_two：加宽两圈（四边各两环）",
            "nx 20",
            "ny 20",
            *common,
            "grow_at 10",
            "grow_ring 2",
        ],
        {"base_nx": 16, "base_ny": 16, "new_nx": 20, "new_ny": 20, "offset_x": 2, "offset_y": 2},
        "nx/ny 记加宽后 20x20；grow_ring 2 => 基底 16x16，旧场落点 offset(2,2)，"
        "新生带为外两圈环（144 格），与 grow_one 同一听边。",
    )

    build_sample(
        "grow_hw",
        [
            "# 07-grow/grow_hw：加高一圈且另加宽一圈（西侧加一列、南侧加一行）",
            "nx 17",
            "ny 17",
            *common,
            "grow_at 10",
            "grow_add_x 1",
            "grow_add_y 1",
            "grow_ox 1",
            "grow_oy 1",
        ],
        {"base_nx": 16, "base_ny": 16, "new_nx": 17, "new_ny": 17, "offset_x": 1, "offset_y": 1},
        "nx/ny 记加宽后 17x17；grow_add_x/y 各 1，grow_ox/oy=1 使旧场贴东北落点，"
        "新生带 = 西列 i=0 + 南行 j=0（共 33 格，L 形）；与其余样本同一听边。",
    )

    print("grow fixtures generated under", FIX)


if __name__ == "__main__":
    main()
