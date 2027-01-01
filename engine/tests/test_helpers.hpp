#pragma once

#include <string>
#include <vector>

#include <doctest/doctest.h>
#include <nlohmann/json.hpp>

#include "frostline/map.hpp"

namespace frostline::testing {

// 8x8, rotationally symmetric, bases in opposite corners.
inline const std::vector<std::string> kCornerMap = {
    "A.......",  //
    "........",  //
    "..*.....",  //
    "...#....",  //
    "....#...",  //
    ".....*..",  //
    "........",  //
    ".......B",  //
};

// 8x8, left-right mirror, bases three tiles apart on row 3. Handy for clashes.
inline const std::vector<std::string> kDuelMap = {
    "........",  //
    "..*..*..",  //
    "........",  //
    "..A..B..",  //
    "........",  //
    "........",  //
    "........",  //
    "........",  //
};

inline MapLoadResult parse_rows(const std::vector<std::string>& rows) {
  return parse_map(nlohmann::json{{"name", "test"}, {"rows", rows}});
}

inline Map make_map(const std::vector<std::string>& rows) {
  MapLoadResult result = parse_rows(rows);
  REQUIRE_MESSAGE(result.map.has_value(), (result.errors.empty() ? "" : result.errors.front()));
  // REQUIRE_MESSAGE above aborts the test if the map is empty.
  // NOLINTNEXTLINE(bugprone-unchecked-optional-access)
  return *result.map;
}

}  // namespace frostline::testing
