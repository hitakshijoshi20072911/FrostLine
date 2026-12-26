#include "frostline/referee.hpp"

#include <algorithm>
#include <chrono>

#include "frostline/protocol.hpp"

namespace frostline {
namespace {

using nlohmann::json;
using Clock = std::chrono::steady_clock;

constexpr std::chrono::milliseconds kEndMessageBudget{100};
constexpr std::size_t kMaxQuotedReply = 120;  // how much of a bad reply to keep in fault details

std::chrono::milliseconds time_left(Clock::time_point deadline) {
  const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - Clock::now());
  return std::max(left, std::chrono::milliseconds{0});
}

std::string quote(const std::string& line) {
  return line.size() <= kMaxQuotedReply ? line : line.substr(0, kMaxQuotedReply) + "...";
}

const char* event_name(EventType type) {
  switch (type) {
    case EventType::Spawn: return "spawn";
    case EventType::Clash: return "clash";
    case EventType::BaseDefense: return "base_defense";
  }
  return "unknown";
}

json event_json(const Event& e) {
  json out = {{"type", event_name(e.type)}, {"x", e.pos.x}, {"y", e.pos.y}};
  if (e.type == EventType::Clash) {
    out["losses"] = e.losses;
  } else {
    out["player"] = e.player;
    out["unit"] = e.unit;
  }
  return out;
}

// One replay frame: the state *after* `state.turn()` turns have been played.
json make_frame(const GameState& state, const std::vector<Claim>& claims, const std::vector<Event>& events) {
  json units = json::array();
  for (const Unit& u : state.units()) units.push_back(json::array({u.id, u.owner, u.pos.x, u.pos.y}));
  json claim_list = json::array();
  for (const Claim& c : claims) claim_list.push_back(json::array({c.pos.x, c.pos.y, c.owner}));
  json event_list = json::array();
  for (const Event& e : events) event_list.push_back(event_json(e));
  return {
      {"turn", state.turn()},      {"energy", state.energy()},        {"scores", state.scores()},
      {"units", std::move(units)}, {"claims", std::move(claim_list)}, {"events", std::move(event_list)},
  };
}

// Mutable bookkeeping for one match, so the turn loop below stays readable.
class MatchRun {
 public:
  MatchRun(const Map& map, const GameConfig& config, const RefereeOptions& options,
           const std::array<Controller*, kPlayerCount>& bots, const std::array<PlayerInfo, kPlayerCount>& players)
      : state_(map, config), options_(options), bots_(bots), players_(players) {}

  MatchOutcome play() {
    std::vector<Claim> initial_claims;
    initial_claims.reserve(static_cast<std::size_t>(kPlayerCount));
    for (int p = 0; p < kPlayerCount; ++p)
      initial_claims.push_back({state_.map().bases[static_cast<std::size_t>(p)], p});
    frames_.push_back(make_frame(state_, initial_claims, {}));

    handshake();
    while (!state_.finished() && !any_forfeit()) {
      play_turn();
    }
    return finish();
  }

 private:
  void handshake() {
    MatchInfo info{options_.seed, options_.turn_ms, {players_[0].name, players_[1].name}};
    const auto budget = std::chrono::milliseconds(options_.init_ms);
    for (int p = 0; p < kPlayerCount; ++p) {
      if (!bot(p).send_line(make_init_message(state_, p, info).dump(), budget)) {
        const std::string reason = bot(p).exit_reason();
        forfeit(p, "crash", reason.empty() ? "bot did not accept the init message" : reason);
      }
    }
    const auto deadline = Clock::now() + budget;
    for (int p = 0; p < kPlayerCount; ++p) {
      while (!forfeited_[static_cast<std::size_t>(p)]) {
        const ReadResult read = bot(p).read_line(time_left(deadline));
        if (read.status == ReadStatus::Timeout) {
          forfeit(p, "init", "no ready message within " + std::to_string(options_.init_ms) + " ms");
        } else if (read.status == ReadStatus::Closed) {
          const std::string reason = bot(p).exit_reason();
          forfeit(p, "crash", reason.empty() ? "bot exited during the handshake" : reason);
        } else if (parse_ready(read.line)) {
          break;
        } else {
          forfeit(p, "init", "expected a ready message, got: " + quote(read.line));
        }
      }
    }
  }

  void play_turn() {
    const int turn = state_.turn();
    for (int p = 0; p < kPlayerCount; ++p) {
      bot(p).discard_pending();
      if (!bot(p).send_line(make_turn_message(state_, p).dump(), std::chrono::milliseconds(options_.turn_ms))) {
        forfeit(p, "crash", "bot stopped reading its input");
      }
    }

    // Both bots compute in parallel, so they share one absolute deadline.
    const auto deadline = Clock::now() + std::chrono::milliseconds(options_.turn_ms);
    std::array<PlayerOrders, kPlayerCount> orders;
    for (int p = 0; p < kPlayerCount; ++p) {
      if (!forfeited_[static_cast<std::size_t>(p)])
        orders[static_cast<std::size_t>(p)] = collect_reply(p, turn, deadline);
    }
    if (any_forfeit()) return;

    const TurnResult result = state_.apply_turn(orders);
    for (std::size_t p = 0; p < kPlayerCount; ++p) ignored_orders_[p] += result.ignored_orders[p];
    frames_.push_back(make_frame(state_, result.claims, result.events));
  }

  PlayerOrders collect_reply(int p, int turn, Clock::time_point deadline) {
    for (;;) {
      const ReadResult read = bot(p).read_line(time_left(deadline));
      if (read.status == ReadStatus::Timeout) {
        strike(p, "timeout", "no reply within " + std::to_string(options_.turn_ms) + " ms");
        return {};
      }
      if (read.status == ReadStatus::Closed) {
        forfeit(p, "crash", "bot exited");
        return {};
      }
      ParsedReply reply = parse_reply(read.line);
      if (!reply.ok) {
        strike(p, "malformed", reply.error + ": " + quote(read.line));
        return {};
      }
      if (reply.turn && *reply.turn != turn) continue;  // a late answer to an earlier turn
      ignored_orders_[static_cast<std::size_t>(p)] += reply.invalid_entries;
      return std::move(reply.orders);
    }
  }

  MatchOutcome finish() {
    MatchOutcome out;
    out.scores = state_.scores();
    out.turns = state_.turn();
    out.faults = faults_;
    out.ignored_orders = ignored_orders_;
    if (forfeited_[0] && forfeited_[1]) {
      out.reason = "forfeit";
    } else if (forfeited_[0] || forfeited_[1]) {
      out.winner = forfeited_[0] ? 1 : 0;
      out.reason = "forfeit";
    } else {
      out.winner = state_.leader();
      out.reason = out.winner ? "score" : "draw";
    }

    const std::string end_line = make_end_message(out.winner, out.reason, out.scores).dump();
    for (int p = 0; p < kPlayerCount; ++p) {
      bot(p).send_line(end_line, kEndMessageBudget);  // best effort: the bot may be gone
      bot(p).stop();
    }

    out.replay = build_replay(out);
    return out;
  }

  json build_replay(const MatchOutcome& out) const {
    const Map& map = state_.map();
    const GameConfig& cfg = state_.config();
    json players = json::array();
    for (const PlayerInfo& info : players_) players.push_back({{"name", info.name}, {"meta", info.meta}});
    return {
        {"format", kReplayFormat},
        {"engine", kEngineVersion},
        {"protocol", kProtocolVersion},
        {"seed", options_.seed},
        {"config",
         {{"max_turns", cfg.max_turns},
          {"start_energy", cfg.start_energy},
          {"spawn_cost", cfg.spawn_cost},
          {"base_income", cfg.base_income},
          {"crystal_income", cfg.crystal_income},
          {"max_units", cfg.max_units},
          {"turn_ms", options_.turn_ms}}},
        {"map",
         {{"name", map.name},
          {"author", map.author},
          {"width", map.width},
          {"height", map.height},
          {"rows", map.rows}}},
        {"players", std::move(players)},
        {"frames", frames_},
        {"result", outcome_summary(out)},
    };
  }

  void strike(int p, const std::string& kind, const std::string& detail) {
    faults_.push_back({p, state_.turn(), kind, detail});
    if (++strikes_[static_cast<std::size_t>(p)] >= options_.max_strikes) {
      forfeited_[static_cast<std::size_t>(p)] = true;
    }
  }

  void forfeit(int p, const std::string& kind, const std::string& detail) {
    faults_.push_back({p, state_.turn(), kind, detail});
    forfeited_[static_cast<std::size_t>(p)] = true;
  }

  [[nodiscard]] bool any_forfeit() const { return forfeited_[0] || forfeited_[1]; }
  Controller& bot(int p) { return *bots_[static_cast<std::size_t>(p)]; }

  GameState state_;
  const RefereeOptions& options_;
  const std::array<Controller*, kPlayerCount>& bots_;
  const std::array<PlayerInfo, kPlayerCount>& players_;
  json frames_ = json::array();
  std::vector<Fault> faults_;
  std::array<int, kPlayerCount> strikes_{};
  std::array<bool, kPlayerCount> forfeited_{};
  std::array<int, kPlayerCount> ignored_orders_{};
};

}  // namespace

MatchOutcome run_match(const Map& map, const GameConfig& config, const RefereeOptions& options,
                       const std::array<Controller*, kPlayerCount>& bots,
                       const std::array<PlayerInfo, kPlayerCount>& players) {
  return MatchRun(map, config, options, bots, players).play();
}

json outcome_summary(const MatchOutcome& outcome) {
  json faults = json::array();
  for (const Fault& f : outcome.faults) {
    faults.push_back({{"player", f.player}, {"turn", f.turn}, {"kind", f.kind}, {"detail", f.detail}});
  }
  return {
      {"winner", outcome.winner ? json(*outcome.winner) : json(nullptr)},
      {"reason", outcome.reason},
      {"scores", outcome.scores},
      {"turns", outcome.turns},
      {"ignored_orders", outcome.ignored_orders},
      {"faults", std::move(faults)},
  };
}

}  // namespace frostline
