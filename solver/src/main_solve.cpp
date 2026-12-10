#include "heatgrid/boundary.hpp"
#include "heatgrid/error_metric.hpp"
#include "heatgrid/grid.hpp"
#include "heatgrid/grid_resize.hpp"
#include "heatgrid/source_term.hpp"
#include "heatgrid/stepper.hpp"

#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>

using namespace heatgrid;

namespace {

// 行式规格装载：跳过空行与 # 注释；键值按 token 解析，兼容加圈扩展键与别名。
std::map<std::string, std::string> load_kv(const std::string& path) {
  std::ifstream in(path);
  if (!in) throw std::runtime_error("cannot open spec: " + path);
  std::map<std::string, std::string> kv;
  std::string line;
  while (std::getline(in, line)) {
    auto hash = line.find('#');
    if (hash != std::string::npos) line = line.substr(0, hash);
    std::istringstream ss(line);
    std::string key, val;
    if (!(ss >> key)) continue;
    if (ss >> val) kv[key] = val;
  }
  return kv;
}

int kv_int(const std::map<std::string, std::string>& kv, const std::string& key, int dflt) {
  auto it = kv.find(key);
  if (it == kv.end()) return dflt;
  try {
    return std::stoi(it->second);
  } catch (...) {
    return dflt;
  }
}

double kv_double(const std::map<std::string, std::string>& kv, const std::string& key, double dflt) {
  auto it = kv.find(key);
  if (it == kv.end()) return dflt;
  try {
    return std::stod(it->second);
  } catch (...) {
    return dflt;
  }
}

GridSpec load_spec(const std::string& path) {
  auto kv = load_kv(path);
  GridSpec s;
  s.nx = kv_int(kv, "nx", s.nx);
  s.ny = kv_int(kv, "ny", s.ny);
  s.dx = kv_double(kv, "dx", s.dx);
  s.dy = kv_double(kv, "dy", s.dy);
  s.alpha = kv_double(kv, "alpha", s.alpha);
  s.dt = kv_double(kv, "dt", s.dt);
  s.steps = kv_int(kv, "steps", s.steps);

  // 加圈事件键（全部可选；缺省时与旧版固定格网路径完全一致）。
  s.grow_at = kv_int(kv, "grow_at", s.grow_at);
  s.grow_ring = kv_int(kv, "grow_ring", kv_int(kv, "rings", kv_int(kv, "pad", 0)));
  s.grow_add_x = kv_int(kv, "grow_add_x", kv_int(kv, "grow_wx", kv_int(kv, "add_nx", 0)));
  s.grow_add_y = kv_int(kv, "grow_add_y", kv_int(kv, "grow_hy", kv_int(kv, "add_ny", 0)));
  s.grow_ox = kv_int(kv, "grow_ox", s.grow_ox);
  s.grow_oy = kv_int(kv, "grow_oy", s.grow_oy);
  s.base_nx = kv_int(kv, "base_nx", kv_int(kv, "old_nx", kv_int(kv, "grow_from_nx", 0)));
  s.base_ny = kv_int(kv, "base_ny", kv_int(kv, "old_ny", kv_int(kv, "grow_from_ny", 0)));

  // 备用约定：nx/ny 记旧尺寸，grow_nx/grow_ny（或 new_nx/new_ny）记加宽后新尺寸。
  const int target_nx = kv_int(kv, "grow_nx", kv_int(kv, "new_nx", 0));
  const int target_ny = kv_int(kv, "grow_ny", kv_int(kv, "new_ny", 0));
  if (target_nx > 0 && target_nx != s.nx) {
    if (s.base_nx <= 0) s.base_nx = s.nx;
    s.nx = target_nx;
  }
  if (target_ny > 0 && target_ny != s.ny) {
    if (s.base_ny <= 0) s.base_ny = s.ny;
    s.ny = target_ny;
  }

  auto mode_it = kv.find("grow_mode");
  if (mode_it != kv.end()) {
    GrowMode m;
    if (parse_grow_mode_token(mode_it->second, m)) s.grow_mode = (m == GrowMode::Cold) ? 1 : 0;
  }

  s.grow_enabled =
      s.grow_ring > 0 || s.grow_add_x > 0 || s.grow_add_y > 0 || s.base_nx > 0 ||
      kv.find("grow_nx") != kv.end() || kv.find("new_nx") != kv.end();
  return s;
}

// 在给定格网尺寸上完成一段 FTCS 推进；与历史主循环逐行同序。
void advance(Field& cur, Field& nxt, const GridSpec& ph,
             const std::vector<SourceItem>& sources, const BoundarySpec& bc, double dt) {
  for (int t = 0; t < ph.steps; ++t) {
    step_explicit(cur, nxt, ph);
    apply_sources(nxt, sources, dt);
    apply_boundary(nxt, bc);
    cur.data.swap(nxt.data);
  }
}

}  // namespace

int main(int argc, char** argv) {
  try {
    if (argc < 6) {
      std::cerr << "usage: heat_solve <spec> <boundary> <sources> <reference.csv> <out.csv> [err_cap] [grow_mode]\n";
      return 2;
    }
    const std::string spec_path = argv[1];
    const std::string bc_path = argv[2];
    const std::string src_path = argv[3];
    const std::string ref_path = argv[4];
    const std::string out_path = argv[5];
    const double err_cap = argc >= 7 ? std::stod(argv[6]) : 1e-3;
    const std::string cli_mode = argc >= 8 ? argv[7] : "";

    GridSpec spec = load_spec(spec_path);
    BoundarySpec bc = load_boundary(bc_path);
    auto sources = load_sources(src_path);

    const GrowMode authority = resolve_grow_mode(cli_mode, spec);

    // 加圈场次：先在「从头钉死」的旧尺寸上跑完同一套推进纪律，
    // 再经 resize 阶段按权威听边生成新生带，输出/对照均使用加宽后的新尺寸。
    GrowPlan plan;
    bool grow = spec.grow_enabled;
    if (grow) {
      plan = make_grow_plan(spec, authority);
    }

    GridSpec phase = spec;
    phase.nx = grow ? plan.base_nx : spec.nx;
    phase.ny = grow ? plan.base_ny : spec.ny;
    phase.steps = spec.steps;

    Field cur = make_uniform(phase, 0.0);
    apply_boundary(cur, bc);
    Field nxt = cur;
    advance(cur, nxt, phase, sources, bc, spec.dt);

    Field result;
    if (grow) {
      result = grow_resize(cur, plan);
      std::cout << "GROW=1\n";
      std::cout << "GROW_MODE=" << grow_mode_token(authority) << "\n";
      std::cout << "GROW_FROM=" << plan.base_nx << "x" << plan.base_ny << "\n";
      std::cout << "GROW_TO=" << plan.new_nx << "x" << plan.new_ny << "\n";
      std::cout << "LINE=加圈场次 " << plan.base_nx << "x" << plan.base_ny
                << " -> " << plan.new_nx << "x" << plan.new_ny
                << "，新生带听边：" << grow_mode_cn(authority) << "\n";
    } else {
      result = std::move(cur);
    }

    save_csv_field(result, out_path);
    Field ref = load_csv_field(ref_path, result.nx, result.ny);
    SolveReport rep = compare_to_reference(result, ref, err_cap);

    std::cout << "OK=" << (rep.ok ? 1 : 0) << "\n";
    std::cout << "MAX_ABS_ERR=" << rep.max_abs_err << "\n";
    std::cout << "ERR_CAP=" << rep.err_cap << "\n";
    std::cout << "SUMMARY=" << rep.summary << "\n";
    for (const auto& line : rep.lines) {
      std::cout << "LINE=" << line << "\n";
    }
    return rep.ok ? 0 : 1;
  } catch (const std::exception& e) {
    std::cerr << "error: " << e.what() << "\n";
    return 3;
  }
}
