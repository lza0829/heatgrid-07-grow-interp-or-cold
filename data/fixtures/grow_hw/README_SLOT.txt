fixture slot grow_hw: 07-grow 加圈新生带场次
================================================
基底（从头钉死、从不加圈的推进纪律）：16x16，alpha=0.2 dt=0.1 steps=20，
边壁 west fixed 1.0 / east fixed 0.0 / south,north insulate，无点热源。

加圈几何（grid_spec.txt 键即契约，场次尺寸页记下的是「加宽后」新宽高）：
  nx/ny 记加宽后 17x17；grow_add_x/y 各 1，grow_ox/oy=1 使旧场贴东北落点，新生带 = 西列 i=0 + 南行 j=0（共 33 格，L 形）；与其余样本同一听边。

新生带听边由权威文件 harness/policies/grow_authority.txt 决定：
  grow_inherit = 带温继承：新生带按旧场最近边缘剖面钳制外插，
                 截面呈从旧场渗出的非零分布（reference_inherit.csv）；
  grow_cold    = 整带冷零：新生带逐格为 0（reference_cold.csv）。
reference.csv 默认与当前权威（grow_inherit）一致。
权威对调后用 scripts/run_grow_matrix.sh 重跑，一圈/两圈/高+宽样本形态同步对调。
