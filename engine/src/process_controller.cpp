// Controller backed by a real child process, using reproc++ so the same code
// works on Linux, macOS and Windows. Pipes are non-blocking: every wait goes
// through poll() with a deadline, so a frozen bot can never freeze the referee.

#include <algorithm>
#include <array>
#include <csignal>
#include <optional>
#include <system_error>

#include <reproc++/reproc.hpp>

#include "frostline/controller.hpp"

namespace frostline {
namespace {

using Clock = std::chrono::steady_clock;

// A single reply larger than this is treated as garbage rather than buffered forever.
constexpr std::size_t kMaxLineBytes = std::size_t{1} << 20;

#ifdef _WIN32
// reproc implements pipes with sockets on Windows, so "no data yet" arrives as the raw
// Winsock code WSAEWOULDBLOCK in system_category. Some standard libraries (MinGW's
// libstdc++) don't map it to std::errc::operation_would_block, so check it directly.
constexpr int kWinsockWouldBlock = 10035;
#endif

// True when a non-blocking read or write simply has nothing to do yet. Anything else
// (broken pipe, bad handle) means the bot is gone.
bool would_block(const std::error_code& ec) {
#ifdef _WIN32
  if (ec.category() == std::system_category() && ec.value() == kWinsockWouldBlock) return true;
#endif
  return ec == std::errc::operation_would_block || ec == std::errc::resource_unavailable_try_again;
}

reproc::milliseconds time_left(Clock::time_point deadline) {
  const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - Clock::now()).count();
  return reproc::milliseconds(static_cast<int>(std::clamp<long long>(left, 0, 60'000)));
}

reproc::stop_actions shutdown_sequence() {
  using reproc::milliseconds;
  using reproc::stop;
  return {{stop::wait, milliseconds(200)}, {stop::terminate, milliseconds(200)}, {stop::kill, milliseconds(200)}};
}

void ignore_sigpipe() {
#ifndef _WIN32
  // Writing to a bot that already exited must return an error, not kill the engine.
  static const bool installed = [] {
    std::signal(SIGPIPE, SIG_IGN);
    return true;
  }();
  (void)installed;
#endif
}

class ProcessController final : public Controller {
 public:
  explicit ProcessController(reproc::process process) : process_(std::move(process)) {}
  ~ProcessController() override { stop(); }

  ProcessController(const ProcessController&) = delete;
  ProcessController& operator=(const ProcessController&) = delete;

  bool send_line(const std::string& line, std::chrono::milliseconds timeout) override {
    if (stopped_ || closed_) return false;
    const std::string data = line + '\n';
    const auto deadline = Clock::now() + timeout;
    std::size_t written = 0;
    while (written < data.size()) {
      const auto* bytes = reinterpret_cast<const std::uint8_t*>(data.data() + written);
      const auto [count, ec] = process_.write(bytes, data.size() - written);
      if (!ec) {
        written += count;
        continue;
      }
      // The bot's stdin is full: wait for it to read, but not past the deadline.
      if (!would_block(ec) || Clock::now() >= deadline) return false;
      const auto [events, poll_ec] = process_.poll(reproc::event::in, time_left(deadline));
      if (poll_ec && !would_block(poll_ec)) return false;
      (void)events;
    }
    return true;
  }

  ReadResult read_line(std::chrono::milliseconds timeout) override {
    const auto deadline = Clock::now() + timeout;
    for (;;) {
      if (auto line = pop_line()) return {ReadStatus::Line, std::move(*line)};
      if (closed_ || stopped_) return {ReadStatus::Closed, {}};
      if (Clock::now() >= deadline) return {ReadStatus::Timeout, {}};

      const auto [events, ec] = process_.poll(reproc::event::out, time_left(deadline));
      if (ec) {
        closed_ = !would_block(ec);
        continue;
      }
      if ((events & reproc::event::out) != 0) read_available();
    }
  }

  void discard_pending() override {
    if (!stopped_ && !closed_) read_available();
    buffer_.clear();
  }

  void stop() override {
    if (stopped_) return;
    stopped_ = true;
    // A failed close is harmless: stop() below ends the process anyway.
    // NOLINTNEXTLINE(bugprone-unused-return-value)
    process_.close(reproc::stream::in);  // well-behaved bots exit when stdin closes
    process_.stop(shutdown_sequence());
  }

 private:
  void read_available() {
    std::array<std::uint8_t, 4096> chunk{};
    for (;;) {
      const auto [count, ec] = process_.read(reproc::stream::out, chunk.data(), chunk.size());
      if (ec) {
        if (!would_block(ec)) closed_ = true;
        return;
      }
      buffer_.append(reinterpret_cast<const char*>(chunk.data()), count);
      if (buffer_.size() > kMaxLineBytes && buffer_.find('\n') == std::string::npos) {
        // Replace the runaway output with a line that will fail to parse,
        // so the referee records a malformed reply instead of hanging.
        buffer_ = "<reply longer than 1 MiB>\n";
        return;
      }
    }
  }

  std::optional<std::string> pop_line() {
    const auto newline = buffer_.find('\n');
    if (newline == std::string::npos) return std::nullopt;
    std::string line = buffer_.substr(0, newline);
    buffer_.erase(0, newline + 1);
    if (!line.empty() && line.back() == '\r') line.pop_back();  // Windows line endings
    return line;
  }

  reproc::process process_;
  std::string buffer_;
  bool closed_ = false;
  bool stopped_ = false;
};

}  // namespace

std::unique_ptr<Controller> launch_process(const BotLaunch& launch, std::string& error) {
  ignore_sigpipe();
  if (launch.command.empty()) {
    error = "bot command is empty";
    return nullptr;
  }

  reproc::options options;
  options.nonblocking = true;
  options.redirect.in.type = reproc::redirect::pipe;
  options.redirect.out.type = reproc::redirect::pipe;
  if (launch.stderr_path.empty()) {
    options.redirect.err.type = reproc::redirect::discard;
  } else {
    options.redirect.err.path = launch.stderr_path.c_str();
  }
  if (!launch.working_dir.empty()) options.working_directory = launch.working_dir.c_str();
  options.stop = shutdown_sequence();

  reproc::process process;
  if (const std::error_code ec = process.start(launch.command, options)) {
    error = "cannot start '" + launch.command.front() + "': " + ec.message();
    return nullptr;
  }
  return std::make_unique<ProcessController>(std::move(process));
}

}  // namespace frostline
