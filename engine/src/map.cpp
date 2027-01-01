#include "frostline/map.hpp"

#include <array>
#include <deque>
#include <fstream>
#include <functional>
#include <sstream>

namespace frostline {
namespace {

constexpr std::size_t kMaxNameLength = 40;

std::optional<Tile> tile_from_char(char c) {
  switch (c) {
    case '.': return Tile::Snow;
    case '#': return Tile::Rock;
    case 'T': return Tile::Pine;
    case '*': return Tile::Crystal;
    case 'A':
    case 'B': return Tile::Base;
    default: return std::nullopt;
  }
}

// Character classes used by the symmetry check: rock and pine count as the same
// wall, and the two bases are expected to swap places under the mirror.
char symmetry_class(char c, bool swap_bases) {
  if (c == 'T') return '#';
  if (swap_bases && c == 'A') return 'B';
  if (swap_bases && c == 'B') return 'A';
  return c;
}

bool symmetric_under(const Map& map, const std::function<Vec2(Vec2)>& transform) {
  for (int y = 0; y < map.height; ++y) {
    for (int x = 0; x < map.width; ++x) {
      const Vec2 mirrored = transform({x, y});
      const char here = map.rows[static_cast<std::size_t>(y)][static_cast<std::size_t>(x)];
      const char there = map.rows[static_cast<std::size_t>(mirrored.y)][static_cast<std::size_t>(mirrored.x)];
      if (symmetry_class(here, false) != symmetry_class(there, true)) return false;
    }
  }
  return true;
}

std::vector<bool> reachable_from(const Map& map, Vec2 start) {
  std::vector<bool> seen(map.tiles.size(), false);
  std::deque<Vec2> queue{start};
  seen[map.index(start)] = true;
  while (!queue.empty()) {
    const Vec2 here = queue.front();
    queue.pop_front();
    for (const Direction dir : {Direction::North, Direction::East, Direction::South, Direction::West}) {
      const Vec2 next = step(here, dir);
      if (map.passable(next) && !seen[map.index(next)]) {
        seen[map.index(next)] = true;
        queue.push_back(next);
      }
    }
  }
  return seen;
}

std::string describe(Vec2 p) {
  return "(" + std::to_string(p.x) + ", " + std::to_string(p.y) + ")";
}

}  // namespace

std::vector<std::string> check_fairness(const Map& map) {
  std::vector<std::string> errors;
  const int w = map.width;
  const int h = map.height;

  const bool rotational = symmetric_under(map, [w, h](Vec2 p) { return Vec2{w - 1 - p.x, h - 1 - p.y}; });
  const bool mirror_lr = symmetric_under(map, [w](Vec2 p) { return Vec2{w - 1 - p.x, p.y}; });
  const bool mirror_tb = symmetric_under(map, [h](Vec2 p) { return Vec2{p.x, h - 1 - p.y}; });
  if (!rotational && !mirror_lr && !mirror_tb) {
    errors.emplace_back(
        "map is not symmetric: it must look the same after a 180-degree rotation or a "
        "left-right / top-bottom mirror, with A and B swapping places");
  }

  const std::vector<bool> reach = reachable_from(map, map.bases[0]);
  if (!reach[map.index(map.bases[1])]) {
    errors.emplace_back("base B cannot be reached from base A");
  }
  for (const Vec2 crystal : map.crystals) {
    if (!reach[map.index(crystal)]) {
      errors.push_back("crystal at " + describe(crystal) + " cannot be reached from the bases");
    }
  }
  return errors;
}

MapLoadResult parse_map(const nlohmann::json& doc) {
  MapLoadResult result;
  auto& errors = result.errors;

  if (!doc.is_object()) {
    errors.emplace_back("map file must contain a JSON object");
    return result;
  }

  Map map;
  if (!doc.contains("name") || !doc["name"].is_string() || doc["name"].get<std::string>().empty()) {
    errors.emplace_back("\"name\" must be a non-empty string");
  } else {
    map.name = doc["name"].get<std::string>();
    if (map.name.size() > kMaxNameLength) errors.emplace_back("\"name\" must be at most 40 characters");
  }
  if (doc.contains("author")) {
    if (doc["author"].is_string())
      map.author = doc["author"].get<std::string>();
    else
      errors.emplace_back("\"author\" must be a string");
  }
  if (doc.contains("description")) {
    if (doc["description"].is_string())
      map.description = doc["description"].get<std::string>();
    else
      errors.emplace_back("\"description\" must be a string");
  }

  if (!doc.contains("rows") || !doc["rows"].is_array() || doc["rows"].empty()) {
    errors.emplace_back("\"rows\" must be a non-empty array of strings");
    return result;
  }
  for (const auto& row : doc["rows"]) {
    if (!row.is_string()) {
      errors.emplace_back("every entry in \"rows\" must be a string");
      return result;
    }
    map.rows.push_back(row.get<std::string>());
  }

  map.height = static_cast<int>(map.rows.size());
  map.width = static_cast<int>(map.rows.front().size());
  for (std::size_t y = 0; y < map.rows.size(); ++y) {
    if (map.rows[y].size() != map.rows.front().size()) {
      errors.push_back("row " + std::to_string(y) + " has a different length from row 0");
      return result;
    }
  }
  if (map.width < kMinMapSide || map.height < kMinMapSide || map.width > kMaxMapSide || map.height > kMaxMapSide) {
    errors.push_back("map must be between 8x8 and 64x64 tiles, got " + std::to_string(map.width) + "x" +
                     std::to_string(map.height));
    return result;
  }

  std::array<int, kPlayerCount> base_count{};
  map.tiles.reserve(static_cast<std::size_t>(map.width) * static_cast<std::size_t>(map.height));
  for (int y = 0; y < map.height; ++y) {
    for (int x = 0; x < map.width; ++x) {
      const char c = map.rows[static_cast<std::size_t>(y)][static_cast<std::size_t>(x)];
      const auto tile = tile_from_char(c);
      if (!tile) {
        errors.push_back(std::string("unknown character '") + c + "' at " + describe({x, y}));
        map.tiles.push_back(Tile::Rock);
        continue;
      }
      map.tiles.push_back(*tile);
      if (c == 'A' || c == 'B') {
        const int player = c == 'A' ? 0 : 1;
        map.bases[static_cast<std::size_t>(player)] = {x, y};
        ++base_count[static_cast<std::size_t>(player)];
      } else if (*tile == Tile::Crystal) {
        map.crystals.push_back({x, y});
      }
    }
  }
  if (base_count[0] != 1 || base_count[1] != 1) {
    errors.emplace_back("map needs exactly one 'A' base and one 'B' base");
  }
  if (map.crystals.empty()) {
    errors.emplace_back("map needs at least one crystal '*'");
  }

  if (errors.empty()) {
    errors = check_fairness(map);
  }
  if (errors.empty()) {
    result.map = std::move(map);
  }
  return result;
}

MapLoadResult load_map_file(const std::filesystem::path& path) {
  std::ifstream file(path, std::ios::binary);
  if (!file) {
    return {std::nullopt, {"cannot open map file: " + path.string()}};
  }
  std::stringstream buffer;
  buffer << file.rdbuf();
  const nlohmann::json doc = nlohmann::json::parse(buffer.str(), nullptr, /*allow_exceptions=*/false);
  if (doc.is_discarded()) {
    return {std::nullopt, {"map file is not valid JSON: " + path.string()}};
  }
  return parse_map(doc);
}

}  // namespace frostline
