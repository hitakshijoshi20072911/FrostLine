#include "frostline/map_generator.hpp"

#include <random>
#include <stdexcept>

#include "frostline/map.hpp"

namespace frostline {

std::vector<std::string> generate_map_rows(std::uint32_t seed, int width, int height) {
  if (width < kMinMapSide || width > kMaxMapSide || height < kMinMapSide || height > kMaxMapSide) {
    throw std::invalid_argument("Map dimensions must be between 8 and 64");
  }

  std::mt19937 rng(seed);
  std::uniform_int_distribution<int> distribution(0, 99);

  std::vector<std::string> rows(static_cast<std::size_t>(height), std::string(static_cast<std::size_t>(width), '.'));

  const int middle_row = height / 2;

  // Generate terrain on the left half and mirror it.
  for (int y = 0; y < height; ++y) {
    for (int x = 0; x < (width + 1) / 2; ++x) {
      // Keep the middle row open so both bases and all crystals
      // remain connected.
      if (y == middle_row) {
        continue;
      }

      const int roll = distribution(rng);
      char tile = '.';

      if (roll < 18) {
        tile = '#';
      } else if (roll < 30) {
        tile = 'T';
      }

      rows[static_cast<std::size_t>(y)][static_cast<std::size_t>(x)] = tile;
      rows[static_cast<std::size_t>(y)][static_cast<std::size_t>(width - 1 - x)] = tile;
    }
  }

  // Put the bases at opposite ends of the open middle row.
  rows[static_cast<std::size_t>(middle_row)][0] = 'A';
  rows[static_cast<std::size_t>(middle_row)][static_cast<std::size_t>(width - 1)] = 'B';

  // Place a mirrored pair of crystals on the guaranteed open route.
  rows[static_cast<std::size_t>(middle_row)][2] = '*';
  rows[static_cast<std::size_t>(middle_row)][static_cast<std::size_t>(width - 3)] = '*';

  return rows;
}

}  // namespace frostline
