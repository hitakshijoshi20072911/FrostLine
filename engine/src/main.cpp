// frostline-engine: command-line entry point.
//
//   frostline-engine run <match.json>             play one match, print the result as JSON
//   frostline-engine validate-map <map.json>...   check maps, one JSON line per file
//   frostline-engine version
//
// Output on stdout is always JSON so the Python tooling can parse it.

#include <array>
#include <chrono>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "frostline/controller.hpp"
#include "frostline/map.hpp"
#include "frostline/match_spec.hpp"
#include "frostline/referee.hpp"

namespace fs = std::filesystem;
using nlohmann::json;

namespace {

constexpr int kExitOk = 0;
constexpr int kExitFailure = 1;
constexpr int kExitUsage = 2;

// Stands in for a bot whose process could not be started, so the match still
// produces a replay with a clear "crash" fault instead of aborting.
class FailedLaunch final : public frostline::Controller {
 public:
  explicit FailedLaunch(std::string reason) : reason_(std::move(reason)) {}
  bool send_line(const std::string&, std::chrono::milliseconds) override { return false; }
  frostline::ReadResult read_line(std::chrono::milliseconds) override { return {frostline::ReadStatus::Closed, {}}; }
  void discard_pending() override {}
  void stop() override {}
  [[nodiscard]] std::string exit_reason() const override { return reason_; }

 private:
  std::string reason_;
};

int print_errors(const std::vector<std::string>& errors) {
  std::cout << json{{"ok", false}, {"errors", errors}}.dump() << '\n';
  return kExitFailure;
}

int print_usage() {
  std::cerr << "usage:\n"
               "  frostline-engine run <match.json>\n"
               "  frostline-engine validate-map <map.json> [more maps...]\n"
               "  frostline-engine version\n";
  return kExitUsage;
}

int command_run(const fs::path& spec_path) {
  std::ifstream file(spec_path, std::ios::binary);
  if (!file) return print_errors({"cannot open match spec: " + spec_path.string()});
  std::stringstream text;
  text << file.rdbuf();
  const json doc = json::parse(text.str(), nullptr, /*allow_exceptions=*/false);
  if (doc.is_discarded()) return print_errors({"match spec is not valid JSON"});

  frostline::SpecResult parsed = frostline::parse_match_spec(doc);
  if (!parsed.spec) return print_errors(parsed.errors);
  frostline::MatchSpec& spec = *parsed.spec;

  frostline::MapLoadResult loaded = frostline::load_map_file(spec.map_path);
  if (!loaded.map) return print_errors(loaded.errors);

  std::error_code ec;
  if (!spec.log_dir.empty()) fs::create_directories(spec.log_dir, ec);

  std::array<std::unique_ptr<frostline::Controller>, frostline::kPlayerCount> owned;
  std::array<frostline::Controller*, frostline::kPlayerCount> bots{};
  std::array<frostline::PlayerInfo, frostline::kPlayerCount> players;
  for (std::size_t i = 0; i < frostline::kPlayerCount; ++i) {
    std::string error;
    owned[i] = frostline::launch_process(spec.bots[i].launch, error);
    if (!owned[i]) owned[i] = std::make_unique<FailedLaunch>(error);
    bots[i] = owned[i].get();
    players[i] = spec.bots[i].info;
  }

  const frostline::MatchOutcome outcome = frostline::run_match(*loaded.map, spec.config, spec.options, bots, players);

  json summary = frostline::outcome_summary(outcome);
  summary["ok"] = true;
  if (!spec.replay_path.empty()) {
    if (spec.replay_path.has_parent_path()) fs::create_directories(spec.replay_path.parent_path(), ec);
    std::ofstream out(spec.replay_path, std::ios::binary);
    if (!out) return print_errors({"cannot write replay: " + spec.replay_path.string()});
    out << outcome.replay.dump();
    summary["replay"] = spec.replay_path.string();
  }
  std::cout << summary.dump() << '\n';
  return kExitOk;
}

int command_validate_maps(const std::vector<std::string>& paths) {
  bool all_ok = true;
  for (const std::string& path : paths) {
    const frostline::MapLoadResult result = frostline::load_map_file(path);
    json line = {{"file", path}, {"ok", result.map.has_value()}, {"errors", result.errors}};
    if (result.map) {
      line["name"] = result.map->name;
      line["width"] = result.map->width;
      line["height"] = result.map->height;
      line["crystals"] = result.map->crystals.size();
    }
    all_ok = all_ok && result.map.has_value();
    std::cout << line.dump() << '\n';
  }
  return all_ok ? kExitOk : kExitFailure;
}

int run_cli(int argc, char** argv) {
  const std::vector<std::string> args(argv + 1, argv + argc);
  if (args.empty()) return print_usage();

  const std::string& command = args.front();
  if (command == "version" || command == "--version") {
    std::cout << json{{"engine", frostline::kEngineVersion},
                      {"protocol", frostline::kProtocolVersion},
                      {"replay_format", frostline::kReplayFormat}}
                     .dump()
              << '\n';
    return kExitOk;
  }
  if (command == "run" && args.size() == 2) return command_run(args[1]);
  if (command == "validate-map" && args.size() >= 2) {
    return command_validate_maps({args.begin() + 1, args.end()});
  }
  return print_usage();
}

}  // namespace

int main(int argc, char** argv) {
  try {
    return run_cli(argc, argv);
  } catch (const std::exception& e) {
    std::fprintf(stderr, "fatal: %s\n", e.what());
    return kExitFailure;
  } catch (...) {
    return kExitFailure;
  }
}
