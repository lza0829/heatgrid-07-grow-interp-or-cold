#pragma once

#include <cstddef>
#include <string>
#include <vector>

namespace heatgrid {

struct GridSpec {
  int nx{32};  // 观测格网列数；加圈场次中为「加宽后」的新宽
  int ny{32};  // 观测格网行数；加圈场次中为「加宽后」的新高
  double dx{1.0};
  double dy{1.0};
  double alpha{0.25};  // thermal diffusivity
  double dt{0.2};
  int steps{40};

  // ---- 中途加圈（grid grow）事件描述 ----
  // 不加圈的场次以下字段全部保持默认，推进路径与旧版逐位一致。
  bool grow_enabled{false};  // 规格中是否出现加圈几何键
  int grow_at{-1};           // 题面叙事中的加圈检查点（步），仅作场次事实记录
  int base_nx{0};            // 从头钉死的旧宽；0 表示由新宽与加圈量反推
  int base_ny{0};             // 从头钉死的旧高；0 表示由新高与加圈量反推
  int grow_ring{0};           // 四边各加的环数（一圈 = 每边 1 格）
  int grow_add_x{0};          // 沿宽度方向新增的总列数
  int grow_add_y{0};          // 沿高度方向新增的总行数
  int grow_ox{-1};            // 旧场在新格网中的列偏移；-1 = 自动（环居中）
  int grow_oy{-1};            // 旧场在新格网中的行偏移；-1 = 自动（环居中）
  int grow_mode{-1};          // 规格自带听边：-1 未声明，0 继承，1 冷零
};

struct Field {
  int nx{0};
  int ny{0};
  std::vector<double> data;

  Field() = default;
  Field(int nx_, int ny_, double fill = 0.0)
      : nx(nx_), ny(ny_), data(static_cast<std::size_t>(nx_ * ny_), fill) {}

  double& at(int i, int j) { return data[static_cast<std::size_t>(j * nx + i)]; }
  double at(int i, int j) const { return data[static_cast<std::size_t>(j * nx + i)]; }
};

struct SourceItem {
  int i{0};
  int j{0};
  double power{0.0};
  std::string name;
};

struct BoundarySpec {
  // 0 = fixed value edge, 1 = insulated (zero gradient)
  int west_mode{0};
  int east_mode{0};
  int south_mode{0};
  int north_mode{0};
  double west_value{0.0};
  double east_value{0.0};
  double south_value{0.0};
  double north_value{0.0};
};

struct SolveReport {
  bool ok{false};
  double max_abs_err{0.0};
  double err_cap{1e-3};
  int asan_clean{-1};  // -1 unknown, 0 fail, 1 pass
  std::string summary;
  std::vector<std::string> lines;
};

}  // namespace heatgrid
