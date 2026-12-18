#include <filesystem>

#include "frostline/map.hpp"
#include "test_helpers.hpp"

using namespace frostline;
using frostline::testing::kCornerMap;
using frostline::testing::kDuelMap;
using frostline::testing::make_map;
using frostline::testing::parse_rows;

namespace {

bool has_error_containing(const MapLoadResult& result, const std::string& text) {
  for (const auto& e : result.errors) {
    if (e.find(text) != std::string::npos) return true;
  }
  return false;
}

}  // namespace

TEST_CASE("a valid map loads with bases and crystals located") {
  const Map map = make_map(kCornerMap);
  CHECK(map.width == 8);
  CHECK(map.height == 8);
  CHECK(map.bases[0] == Vec2{0, 0});
  CHECK(map.bases[1] == Vec2{7, 7});
  REQUIRE(map.crystals.size() == 2);
  CHECK(map.crystals[0] == Vec2{2, 2});
  CHECK(map.at({3, 3}) == Tile::Rock);
  CHECK_FALSE(map.passable({3, 3}));
  CHECK_FALSE(map.passable({-1, 0}));
  CHECK(map.passable({1, 0}));
}

TEST_CASE("left-right and top-bottom mirrors are accepted") {
  CHECK(parse_rows(kDuelMap).map.has_value());

  std::vector<std::string> top_bottom = kDuelMap;  // transpose the duel map
  for (int y = 0; y < 8; ++y) {
    for (int x = 0; x < 8; ++x)
      top_bottom[static_cast<std::size_t>(y)][static_cast<std::size_t>(x)] =
          kDuelMap[static_cast<std::size_t>(x)][static_cast<std::size_t>(y)];
  }
  CHECK(parse_rows(top_bottom).map.has_value());
}

TEST_CASE("pine and rock count as the same wall for symmetry") {
  auto rows = kCornerMap;
  rows[3][3] = 'T';  // its mirror at (4, 4) stays '#'
  CHECK(parse_rows(rows).map.has_value());
}

TEST_CASE("a 64x64 map is accepted") {
  std::vector<std::string> rows(64, std::string(64, '.'));
  rows[0][0] = 'A';
  rows[63][63] = 'B';
  rows[1][1] = '*';
  rows[62][62] = '*';
  const MapLoadResult result = parse_rows(rows);
  REQUIRE(result.map.has_value());
  CHECK(result.map->width == 64);
  CHECK(result.map->height == 64);
}

TEST_CASE("structural problems are reported") {
  SUBCASE("unknown character") {
    auto rows = kCornerMap;
    rows[1][1] = '?';
    CHECK(has_error_containing(parse_rows(rows), "unknown character"));
  }
  SUBCASE("non-string row") {
    nlohmann::json rows = kCornerMap;
    rows[0] = 42;
    const auto result = parse_map(nlohmann::json{{"name", "test"}, {"rows", rows}});
    CHECK_FALSE(result.map.has_value());
    CHECK(has_error_containing(result, "must be a string"));
  }
  SUBCASE("ragged rows") {
    auto rows = kCornerMap;
    rows[2] += ".";
    CHECK(has_error_containing(parse_rows(rows), "different length"));
  }
  SUBCASE("too small") {
    CHECK(has_error_containing(parse_rows({"A..*", "*..B", "....", "...."}), "between 8x8 and 64x64"));
  }
  SUBCASE("too wide") {
    std::vector<std::string> rows(8, std::string(65, '.'));
    rows[0][0] = 'A';
    rows[0][64] = 'B';
    rows[1][1] = '*';
    rows[1][63] = '*';
    const auto result = parse_rows(rows);
    CHECK_FALSE(result.map.has_value());
    CHECK(has_error_containing(result, "between 8x8 and 64x64"));
  }
  SUBCASE("missing base") {
    auto rows = kCornerMap;
    rows[7][7] = '.';
    CHECK(has_error_containing(parse_rows(rows), "exactly one 'A' base and one 'B' base"));
  }
  SUBCASE("no crystals") {
    auto rows = kCornerMap;
    rows[2][2] = '.';
    rows[5][5] = '.';
    CHECK(has_error_containing(parse_rows(rows), "at least one crystal"));
  }
  SUBCASE("missing name") {
    const auto result = parse_map(nlohmann::json{{"rows", kCornerMap}});
    CHECK(has_error_containing(result, "\"name\""));
  }
  SUBCASE("empty name") {
    const auto result = parse_map(nlohmann::json{{"name", ""}, {"rows", kCornerMap}});
    CHECK_FALSE(result.map.has_value());
    CHECK(has_error_containing(result, "non-empty string"));
  }
  SUBCASE("name longer than 40 characters") {
    const auto result = parse_map(nlohmann::json{{"name", std::string(41, 'a')}, {"rows", kCornerMap}});
    CHECK_FALSE(result.map.has_value());
    CHECK(has_error_containing(result, "at most 40 characters"));
  }
}

TEST_CASE("fairness problems are reported") {
  SUBCASE("asymmetric map") {
    auto rows = kCornerMap;
    rows[1][4] = '#';
    CHECK(has_error_containing(parse_rows(rows), "not symmetric"));
  }
  SUBCASE("walled-off crystal") {
    // Crystal at (2,2) boxed in by rocks, mirrored around (5,5).
    const std::vector<std::string> rows = {
        "A.......",  //
        "..#.....",  //
        ".#*#....",  //
        "..#.....",  //
        ".....#..",  //
        "....#*#.",  //
        ".....#..",  //
        ".......B",  //
    };
    CHECK(has_error_containing(parse_rows(rows), "cannot be reached"));
  }
}

TEST_CASE("every map shipped in maps/ is valid") {
  const std::filesystem::path maps_dir = std::filesystem::path(FROSTLINE_REPO_ROOT) / "maps";
  REQUIRE(std::filesystem::is_directory(maps_dir));
  int checked = 0;
  for (const auto& entry : std::filesystem::directory_iterator(maps_dir)) {
    if (entry.path().extension() != ".json") continue;
    const MapLoadResult result = load_map_file(entry.path());
    INFO(entry.path().string());
    CHECK_MESSAGE(result.map.has_value(), (result.errors.empty() ? "" : result.errors.front()));
    ++checked;
  }
  CHECK(checked >= 3);
}
