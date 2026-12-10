# 热格（heatgrid）

二维热传导有限差分求解器观测底座。端口：观测页 `9900`，控制面 `14900`。

```bash
docker compose down -v
docker compose up -d --build
```

打开 http://127.0.0.1:9900

## 07-grow：中途加圈后的新生带听边

加圈场次先在「从头钉死、从不加圈」的基底格网上跑完同一套 FTCS 推进纪律，
再做纯尺寸变换（resize）生成加宽后的场；新生带形态由**权威听边**决定，
一圈 / 两圈 / 加高+加宽各笔必须同一边：

| 听边令牌 | 含义 | 新生带形态 | 匹配参考 |
| --- | --- | --- | --- |
| `grow_inherit`（带温继承） | 旧场最近边缘钳制外插（edge-seep） | 非零、沿带变化的渗出分布，绝不整带为零 | `reference_inherit.csv`（`reference.csv` 默认同档） |
| `grow_cold`（整带冷零） | 新带逐格填 0 | 全带精确为零，不含任何旧场内点温度 | `reference_cold.csv` |

场次（`data/fixtures/`，`grid_spec.txt` 的 `nx/ny` 记**加宽后新宽高**）：

- `grow_one`：加宽一圈，16×16 → 18×18，旧场落点 offset(1,1)，新生带 68 格；
- `grow_two`：加宽两圈，16×16 → 20×20，offset(2,2)，新生带 144 格；
- `grow_hw`：加高一圈且另加宽一圈（西列+南行 L 带），16×16 → 17×17，33 格。

权威解析优先级（每次进程启动重新读盘，冷启即贴新听边）：

1. 求解器第 8 个命令行参数（`grow_inherit` / `grow_cold`，兼容 `inherit`/`cold`/中文）；
2. 环境变量 `HEATGRID_GROW_MODE`（或 `GROW_MODE`）；
3. 权威开关文件 `harness/policies/grow_authority.txt`（令牌行 `authority grow_<edge>`）；
4. 夹具规格内 `grow_mode`；
5. 默认 `grow_inherit`。

权威对调与巡检命令：

```bash
scripts/grow_authority.sh status          # 查看当前听边
scripts/grow_authority.sh cold            # 对调为整带冷零（再跑即翻转）
scripts/grow_authority.sh inherit         # 对调回带温继承

scripts/run_grow_matrix.sh auto           # 按权威文件跑三笔 + 形态巡检（参考档自动匹配）
scripts/run_grow_matrix.sh both           # 两档各跑一遍互证
scripts/grow_check.py --fixture data/fixtures/grow_one \
  --out data/runs/grow/grow_one_inherit.csv --mode inherit
```

矩阵要求每笔：求解器 `OK=1` 且对 Mode 匹配参考 `MAX_ABS_ERR` 在帽内、
`GROW_BAND_OK=1`（继承档：非零且有沿带变化；冷零档：max|v|≤1e-6）。
通关并表（`POST /api/suite`）含「加圈新生带」一项，真实执行该矩阵；
场次装载页（`GET /api/grid`）逐笔列出基底尺寸、尺寸页新宽高、落点偏移与新生带格数。

访存巡检：`scripts/run_asan.sh` 保根基底场次干净；`scripts/run_asan_matrix.sh`
另对全部 `grow_*` 夹具两档听边跑 ASAN。邻签槽 `slot_a_baseline` /
`slot_b_neighbor` 不参与加圈发现、尺寸与截面保持原样。
