#include <stdexcept>

#include "frostline/map.hpp"
#include "frostline/map_generator.hpp"
#include "test_helpers.hpp"

using namespace frostline;

TEST_CASE("map generation is deterministic for the same seed") {
  const auto first = generate_map_rows(42, 24, 24);
  const auto second = generate_map_rows(42, 24, 24);

  CHECK(first == second);
}

TEST_CASE("generated maps have left-right symmetry") {
  const auto rows = generate_map_rows(42, 24, 24);

  REQUIRE(rows.size() == 24);

  for (int y = 0; y < 24; ++y) {
    REQUIRE(rows[static_cast<std::size_t>(y)].size() == 24);

    for (int x = 0; x < 12; ++x) {
      const char left = rows[static_cast<std::size_t>(y)][static_cast<std::size_t>(x)];
      const char right = rows[static_cast<std::size_t>(y)][static_cast<std::size_t>(23 - x)];

      if (left == 'A') {
        CHECK(right == 'B');
      } else if (left == 'B') {
        CHECK(right == 'A');
      } else {
        CHECK(left == right);
      }
    }
  }
}

TEST_CASE("generated maps respect dimension limits") {
  SUBCASE("minimum dimensions are accepted") {
    CHECK_NOTHROW(generate_map_rows(1, 8, 8));
  }

  SUBCASE("maximum dimensions are accepted") {
    CHECK_NOTHROW(generate_map_rows(1, 64, 64));
  }

  SUBCASE("dimensions below the minimum are rejected") {
    CHECK_THROWS_AS(generate_map_rows(1, 7, 24), std::invalid_argument);
  }

  SUBCASE("dimensions above the maximum are rejected") {
    CHECK_THROWS_AS(generate_map_rows(1, 24, 65), std::invalid_argument);
  }
}

TEST_CASE("100 generated maps pass map validation") {
  for (std::uint32_t seed = 0; seed < 100; ++seed) {
    const auto rows = generate_map_rows(seed, 24, 24);
    const auto result = parse_map(nlohmann::json{{"name", "Generated map"}, {"rows", rows}});

    INFO("Seed: " << seed);
    CHECK_MESSAGE(result.map.has_value(), (result.errors.empty() ? "" : result.errors.front()));
  }
}
