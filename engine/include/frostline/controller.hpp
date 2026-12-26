#pragma once

// A Controller is the referee's line-based connection to one bot. The real one
// runs a child process; tests substitute scripted fakes so the referee can be
// tested without spawning anything.

#include <chrono>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace frostline {

enum class ReadStatus : std::uint8_t { Line, Timeout, Closed };

struct ReadResult {
  ReadStatus status = ReadStatus::Timeout;
  std::string line;  // without the trailing newline; set when status == Line
};

class Controller {
 public:
  virtual ~Controller() = default;

  // Writes `line` plus a newline. False means the bot is gone or stopped reading.
  virtual bool send_line(const std::string& line, std::chrono::milliseconds timeout) = 0;

  // Waits up to `timeout` for one complete line of output.
  virtual ReadResult read_line(std::chrono::milliseconds timeout) = 0;

  // Drops output that arrived late for an earlier turn.
  virtual void discard_pending() = 0;

  // Ends the bot. Safe to call more than once.
  virtual void stop() = 0;

  // Why the bot is gone, when known (e.g. "cannot start 'python3'"). Used in fault details.
  [[nodiscard]] virtual std::string exit_reason() const { return {}; }
};

struct BotLaunch {
  std::vector<std::string> command;  // argv; command[0] is the program
  std::string working_dir;           // empty: inherit the engine's directory
  std::string stderr_path;           // empty: discard the bot's stderr
};

// Starts the bot process. Returns nullptr and fills `error` if it cannot start.
std::unique_ptr<Controller> launch_process(const BotLaunch& launch, std::string& error);

}  // namespace frostline
