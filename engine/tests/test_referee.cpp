#include <deque>
#include <functional>

#include "frostline/referee.hpp"
#include "test_helpers.hpp"

using namespace frostline;
using frostline::testing::kCornerMap;
using frostline::testing::make_map;
using nlohmann::json;

namespace {

// A fake bot driven by a function: it receives each turn message and returns
// the reply line, or nullopt to stay silent (which the referee sees as a timeout).
class ScriptedBot final : public Controller {
 public:
  using Brain = std::function<std::optional<std::string>(const json& turn)>;

  explicit ScriptedBot(Brain brain, int crash_on_turn = -1) : brain_(std::move(brain)), crash_on_turn_(crash_on_turn) {}

  bool send_line(const std::string& line, std::chrono::milliseconds) override {
    if (dead_) return false;
    const json msg = json::parse(line);
    received_.push_back(msg);
    if (msg["type"] == "init") {
      outbox_.emplace_back(R"({"type":"ready","name":"scripted"})");
    } else if (msg["type"] == "turn") {
      if (msg["turn"] == crash_on_turn_) {
        dead_ = true;
        return true;
      }
      if (auto reply = brain_(msg)) queue_lines(*reply);
    }
    return true;
  }

  // Splits on newlines the way a real pipe would deliver them.
  void queue_lines(const std::string& text) {
    std::size_t start = 0;
    while (start <= text.size()) {
      const std::size_t end = text.find('\n', start);
      outbox_.push_back(text.substr(start, end == std::string::npos ? std::string::npos : end - start));
      if (end == std::string::npos) break;
      start = end + 1;
    }
  }

  ReadResult read_line(std::chrono::milliseconds) override {
    if (!outbox_.empty()) {
      std::string line = outbox_.front();
      outbox_.pop_front();
      return {ReadStatus::Line, line};
    }
    return {dead_ ? ReadStatus::Closed : ReadStatus::Timeout, {}};
  }

  void discard_pending() override {}
  void stop() override { stopped_ = true; }

  std::vector<json> received_;
  bool stopped_ = false;

 private:
  Brain brain_;
  int crash_on_turn_;
  std::deque<std::string> outbox_;
  bool dead_ = false;
};

std::optional<std::string> idle(const json&) {
  return std::string("{}");
}

// Moves every unit it owns one step east each turn.
std::optional<std::string> march_east(const json& turn) {
  json orders = json::array();
  for (const json& u : turn["units"]) {
    if (u["owner"] == turn["you"]) orders.push_back({{"unit", u["id"]}, {"move", "E"}});
  }
  return json{{"turn", turn["turn"]}, {"orders", orders}}.dump();
}

MatchOutcome play(ScriptedBot& a, ScriptedBot& b, int max_turns = 10) {
  const Map map = make_map(kCornerMap);
  GameConfig config;
  config.max_turns = max_turns;
  const std::array<Controller*, 2> bots{&a, &b};
  const std::array<PlayerInfo, 2> players{PlayerInfo{"a", json{{"avatar", "builtin/frost-fox"}}}, PlayerInfo{"b"}};
  return run_match(map, config, RefereeOptions{}, bots, players);
}

}  // namespace

TEST_CASE("two idle bots draw and the replay records every turn") {
  ScriptedBot a(idle);
  ScriptedBot b(idle);
  const MatchOutcome out = play(a, b);

  CHECK_FALSE(out.winner.has_value());
  CHECK(out.reason == "draw");
  CHECK(out.turns == 10);
  CHECK(out.faults.empty());
  CHECK(a.stopped_);
  CHECK(b.stopped_);
  CHECK(a.received_.back()["type"] == "end");

  const json& replay = out.replay;
  CHECK(replay["format"] == kReplayFormat);
  CHECK(replay["frames"].size() == 11);  // initial frame + one per turn
  CHECK(replay["frames"][0]["claims"].size() == 2);
  CHECK(replay["players"][0]["meta"]["avatar"] == "builtin/frost-fox");
  CHECK(replay["result"]["reason"] == "draw");
}

TEST_CASE("the bot that claims more ground wins on score") {
  ScriptedBot a(march_east);
  ScriptedBot b(idle);
  const MatchOutcome out = play(a, b, 5);
  CHECK(out.winner == 0);
  CHECK(out.reason == "score");
  CHECK(out.scores[0] == 6);
}

TEST_CASE("three timeouts forfeit the match") {
  ScriptedBot a([](const json&) { return std::nullopt; });
  ScriptedBot b(idle);
  const MatchOutcome out = play(a, b);
  CHECK(out.winner == 1);
  CHECK(out.reason == "forfeit");
  REQUIRE(out.faults.size() == 3);
  CHECK(out.faults[0].kind == "timeout");
  CHECK(out.turns == 2);  // turns 0 and 1 were played, the third timeout ended it
}

TEST_CASE("malformed replies count as strikes") {
  ScriptedBot a(idle);
  ScriptedBot b([](const json&) { return std::string("print debugging to stdout"); });
  const MatchOutcome out = play(a, b);
  CHECK(out.winner == 0);
  CHECK(out.faults.at(0).kind == "malformed");
}

TEST_CASE("a crash forfeits immediately") {
  ScriptedBot a(idle, /*crash_on_turn=*/4);
  ScriptedBot b(idle);
  const MatchOutcome out = play(a, b);
  CHECK(out.winner == 1);
  REQUIRE(out.faults.size() == 1);
  CHECK(out.faults[0].kind == "crash");
  CHECK(out.faults[0].turn == 4);
}

TEST_CASE("late replies for an earlier turn are skipped") {
  // Each turn, first sends a stale reply tagged with the previous turn, then the real one.
  ScriptedBot a([](const json& turn) -> std::optional<std::string> {
    const json stale = {{"turn", turn["turn"].get<int>() - 1}, {"orders", json::array()}};
    return stale.dump() + "\n" + *march_east(turn);
  });
  ScriptedBot b(idle);
  const MatchOutcome out = play(a, b, 3);
  CHECK(out.faults.empty());
  CHECK(out.winner == 0);
  CHECK(out.scores[0] == 4);  // the real orders were applied every turn
}
