#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace frostline {

// Generates a deterministic, left-right symmetric map.
// Width and height must each be between 8 and 64.
std::vector<std::string> generate_map_rows(std::uint32_t seed, int width, int height);

}  // namespace frostline
