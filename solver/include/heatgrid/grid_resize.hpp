#pragma once

#include "heatgrid/types.hpp"

#include <string>

namespace heatgrid {

// 加圈后新生带听哪一边（权威听边）。
// Inherit = 带温继承：新生带呈从旧场边缘渗出的非零分布（interp/edge-seep）。
// Cold    = 整带冷零：新生带逐格为 0，不得带任何旧场温度。
enum class GrowMode { Inherit = 0, Cold = 1 };

struct GrowPlan {
  int base_nx{0};  // 从头钉死的旧格网宽
  int base_ny{0};  // 从头钉死的旧格网高
  int new_nx{0};   // 加宽后的新宽（场次尺寸页记下的 nx）
  int new_ny{0};   // 加宽后的新高（场次尺寸页记下的 ny）
  int offset_x{0}; // 旧场在新格网中的列偏移
  int offset_y{0}; // 旧场在新格网中的行偏移
  GrowMode mode{GrowMode::Inherit};
};

// 由规格构造加圈计划：反推旧尺寸与旧场落点，校验几何自洽。
GrowPlan make_grow_plan(const GridSpec& spec, GrowMode mode);

// 纯场变换：把基底旧场 cur 加宽到 plan 的新尺寸，并按听边填充新生带。
// 继承档用旧场最近边缘值做钳制外插（整数格下即边缘剖面渗出）；
// 冷零档新生带严格填 0。旧场落入区域逐格原样保留。
Field grow_resize(const Field& cur, const GrowPlan& plan);

// 题面骨架留下的桩签名（grid_resize 空桩），按同一语义接线：
// 把 cur 扩到 nx×ny；mode==1 冷零，其余按带温继承（居中放置旧场）。
Field resize_grid(const Field& cur, int nx, int ny, int mode);

// 权威解析，优先级：
//   命令行第 8 参 > 环境 HEATGRID_GROW_MODE > HEATGRID_GROW_AUTHORITY 文件
//   > 仓库 harness/policies/grow_authority.txt（及同名无扩展/符号链接）
//   > 规格内 grow_mode > 默认带温继承。
// 每次调用都重新读盘，权威对调后新进程/新调用立即贴新听边。
GrowMode resolve_grow_mode(const std::string& cli_override, const GridSpec& spec);

const char* grow_mode_token(GrowMode mode);  // "grow_inherit" / "grow_cold"
const char* grow_mode_cn(GrowMode mode);    // 中文结论
bool parse_grow_mode_token(const std::string& token, GrowMode& out);

}  // namespace heatgrid
