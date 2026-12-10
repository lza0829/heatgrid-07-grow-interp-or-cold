#include "heatgrid/grid_resize.hpp"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <filesystem>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#if defined(__linux__)
#include <unistd.h>
#endif

namespace heatgrid {

namespace fs = std::filesystem;

namespace {

std::string to_lower(std::string s) {
  for (char& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return s;
}

std::string trim(const std::string& s) {
  size_t a = 0;
  while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
  size_t b = s.size();
  while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
  return s.substr(a, b - a);
}

// 把一行/一个令牌里的权威说法映射到听边；认 slug、英文别名与中文轴词。
bool token_to_mode(const std::string& raw, GrowMode& out) {
  std::string t = to_lower(trim(raw));
  if (t.empty()) return false;
  // 去掉 key=value / key: value 形式里的键前缀
  for (const char sep : {'=', ':'}) {
    auto p = t.find(sep);
    if (p != std::string::npos) t = trim(t.substr(p + 1));
  }
  // 去掉常见标点
  for (char& c : t) {
    if (c == '-' || c == '_' || c == ' ' || c == '.') c = '_';
  }
  if (t == "grow_inherit" || t == "inherit" || t == "interp" || t == "interpolate" ||
      t == "edge_seep" || t == "seep" || t == "keep" || t == "nonzero" ||
      t == "non_zero" || t == "nz" || t == "with_temperature" ||
      t.find("inherit") != std::string::npos || t.find("feiling") != std::string::npos) {
    out = GrowMode::Inherit;
    return true;
  }
  if (t == "grow_cold" || t == "cold" || t == "zero" || t == "zeros" ||
      t == "all_zero" || t == "cold_zero" || t == "wipe" || t == "clear" ||
      t.find("cold") != std::string::npos || t.find("zero") != std::string::npos) {
    out = GrowMode::Cold;
    return true;
  }
  // 中文轴词（UTF-8 原样比较）
  if (raw.find("继承") != std::string::npos || raw.find("非零") != std::string::npos ||
      raw.find("渗出") != std::string::npos || raw.find("带温") != std::string::npos) {
    out = GrowMode::Inherit;
    return true;
  }
  if (raw.find("冷零") != std::string::npos || raw.find("全零") != std::string::npos ||
      raw.find("整带冷") != std::string::npos) {
    out = GrowMode::Cold;
    return true;
  }
  return false;
}

bool parse_authority_text(const std::string& text, GrowMode& mode) {
  // 先按行去掉注释，再逐令牌扫描；文件里任何一个已知权威令牌都算数。
  std::istringstream lines(text);
  std::string line;
  while (std::getline(lines, line)) {
    auto hash = line.find('#');
    if (hash != std::string::npos) line = line.substr(0, hash);
    std::istringstream ss(line);
    std::string tok;
    while (ss >> tok) {
      if (token_to_mode(tok, mode)) return true;
    }
  }
  return false;
}

std::string exe_root() {
#if defined(__linux__)
  char buf[4096];
  ssize_t n = ::readlink("/proc/self/exe", buf, sizeof(buf) - 1);
  if (n > 0) {
    buf[n] = '\0';
    fs::path exe(buf);
    // <root>/build/<variant>/heat_solve -> 上两级即仓库根
    fs::path d = exe.parent_path();  // .../build/normal
    if ((!d.empty() && d.filename() == "normal") ||
        (!d.empty() && d.filename() == "asan")) {
      d = d.parent_path();  // .../build
    }
    return d.parent_path().string();  // repo root
  }
#endif
  return "";
}

bool read_authority_file(const fs::path& p, GrowMode& mode) {
  std::error_code ec;
  fs::path target = p;
  if (fs::is_symlink(p, ec)) {
    auto link = fs::read_symlink(p, ec);
    if (!ec && !link.empty()) {
      GrowMode linked;
      if (token_to_mode(link.filename().string(), linked)) mode = linked;
      target = fs::weakly_canonical(p.parent_path() / link, ec);
    }
  }
  std::ifstream in(target);
  if (!in) return false;
  std::stringstream ss;
  ss << in.rdbuf();
  if (parse_authority_text(ss.str(), mode)) return true;
  // 符号链接名本身可能就是权威令牌
  return token_to_mode(p.filename().string(), mode);
}

void collect_authority_candidates(std::vector<fs::path>& out) {
  const char* root_env = std::getenv("HEATGRID_ROOT");
  const std::string eroot = root_env ? root_env : "";
  const std::string xroot = exe_root();
  const std::string cwd = fs::current_path().string();
  auto add = [&](const std::string& root) {
    if (root.empty()) return;
    out.push_back(fs::path(root) / "harness" / "policies" / "grow_authority.txt");
    out.push_back(fs::path(root) / "harness" / "policies" / "grow_authority");
  };
  const char* explicit_auth = std::getenv("HEATGRID_GROW_AUTHORITY");
  if (explicit_auth && *explicit_auth) out.push_back(fs::path(explicit_auth));
  add(eroot);
  add(xroot);
  add(cwd);
  out.push_back("/app/harness/policies/grow_authority.txt");
  out.push_back("/app/harness/policies/grow_authority");
}

}  // namespace

const char* grow_mode_token(GrowMode mode) {
  return mode == GrowMode::Cold ? "grow_cold" : "grow_inherit";
}

const char* grow_mode_cn(GrowMode mode) {
  return mode == GrowMode::Cold ? "整带冷零" : "带温继承";
}

bool parse_grow_mode_token(const std::string& token, GrowMode& out) {
  return token_to_mode(token, out);
}

GrowPlan make_grow_plan(const GridSpec& s, GrowMode mode) {
  GrowPlan p;
  p.new_nx = s.nx;
  p.new_ny = s.ny;
  int add_x = s.grow_add_x;
  int add_y = s.grow_add_y;
  if (s.grow_ring > 0) {
    add_x = 2 * s.grow_ring;
    add_y = 2 * s.grow_ring;
  }
  p.base_nx = s.base_nx > 0 ? s.base_nx : s.nx - add_x;
  p.base_ny = s.base_ny > 0 ? s.base_ny : s.ny - add_y;
  if (p.base_nx <= 0 || p.base_ny <= 0) {
    throw std::runtime_error("grow spec: base grid dims must be positive "
                              "(check nx/ny vs grow_ring/grow_add_*)");
  }
  if (p.new_nx < p.base_nx || p.new_ny < p.base_ny) {
    throw std::runtime_error("grow spec: new dims must not be smaller than pinned base dims");
  }
  if (s.grow_ox >= 0) p.offset_x = s.grow_ox;
  else p.offset_x = (s.grow_ring > 0) ? s.grow_ring : 0;
  if (s.grow_oy >= 0) p.offset_y = s.grow_oy;
  else p.offset_y = (s.grow_ring > 0) ? s.grow_ring : 0;
  if (p.offset_x < 0 || p.offset_y < 0 ||
      p.offset_x + p.base_nx > p.new_nx || p.offset_y + p.base_ny > p.new_ny) {
    throw std::runtime_error("grow spec: old field placement does not fit the new grid");
  }
  p.mode = mode;
  return p;
}

Field grow_resize(const Field& cur, const GrowPlan& p) {
  if (cur.nx != p.base_nx || cur.ny != p.base_ny) {
    throw std::runtime_error("grow resize: source field size does not match grow plan base");
  }
  Field out(p.new_nx, p.new_ny, 0.0);
  for (int j = 0; j < p.new_ny; ++j) {
    for (int i = 0; i < p.new_nx; ++i) {
      const bool inside =
          p.offset_y <= j && j < p.offset_y + p.base_ny &&
          p.offset_x <= i && i < p.offset_x + p.base_nx;
      if (inside) {
        out.at(i, j) = cur.at(i - p.offset_x, j - p.offset_y);
      } else if (p.mode == GrowMode::Inherit) {
        // 钳制到旧场最近边缘：新带拿到的是旧场边缘剖面的渗出分布（整数格外插）。
        const int li = std::clamp(i - p.offset_x, 0, p.base_nx - 1);
        const int lj = std::clamp(j - p.offset_y, 0, p.base_ny - 1);
        out.at(i, j) = cur.at(li, lj);
      } else {
        out.at(i, j) = 0.0;  // 整带冷零：不带入任何旧场温度
      }
    }
  }
  return out;
}

Field resize_grid(const Field& cur, int nx, int ny, int mode) {
  if (nx < cur.nx || ny < cur.ny) {
    throw std::runtime_error("resize_grid: only widening is supported for the grow topic");
  }
  GrowMode gm = (mode == 1) ? GrowMode::Cold : GrowMode::Inherit;
  GrowPlan p;
  p.base_nx = cur.nx;
  p.base_ny = cur.ny;
  p.new_nx = nx;
  p.new_ny = ny;
  p.offset_x = (nx - cur.nx) / 2;  // 居中加圈；奇数余量落在西/南侧
  p.offset_y = (ny - cur.ny) / 2;
  p.mode = gm;
  return grow_resize(cur, p);
}

GrowMode resolve_grow_mode(const std::string& cli_override, const GridSpec& spec) {
  GrowMode mode = GrowMode::Inherit;  // 最终兜底：第一听边「带温继承」

  if (!cli_override.empty()) {
    if (parse_grow_mode_token(cli_override, mode)) return mode;
    std::cerr << "grow: unrecognized mode override '" << cli_override
              << "', falling back to authority\n";
  }

  if (const char* env_mode = std::getenv("HEATGRID_GROW_MODE")) {
    if (parse_grow_mode_token(env_mode, mode)) return mode;
  }
  if (const char* env_mode2 = std::getenv("GROW_MODE")) {
    if (parse_grow_mode_token(env_mode2, mode)) return mode;
  }

  std::vector<fs::path> candidates;
  collect_authority_candidates(candidates);
  for (const auto& p : candidates) {
    std::error_code ec;
    if (!fs::exists(p, ec)) continue;
    GrowMode file_mode;
    if (read_authority_file(p, file_mode)) {
      return file_mode;
    }
  }

  if (spec.grow_mode >= 0) {
    return spec.grow_mode == 1 ? GrowMode::Cold : GrowMode::Inherit;
  }
  return mode;
}

}  // namespace heatgrid
