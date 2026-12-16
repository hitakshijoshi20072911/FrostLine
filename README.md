# Frostline Arena

**Write a bot. Capture the frozen map. Climb the ladder.**

[![CI](https://github.com/hitakshijoshi20072911/FrostLine/actions/workflows/ci.yml/badge.svg)](https://github.com/hitakshijoshi20072911/FrostLine/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-4f6b45.svg)](LICENSE)
[![Good first issues](https://img.shields.io/github/issues/hitakshijoshi20072911/FrostLine/good%20first%20issue?color=3f7f93)](https://github.com/hitakshijoshi20072911/FrostLine/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)

Frostline Arena is a bot battle game. Two programs control teams of pixel creatures on a snowy grid; every tile a creature
steps on becomes its team's territory, crystals pay energy, energy buys more creatures. After 300 turns, the bigger
territory wins.

![A battle in progress: amber and tide territory spreading across a snowy map](docs/images/battle.png)

- **The engine is C++20.** It runs matches deterministically, enforces time limits and writes replays.
- **The server is Python (FastAPI).** It runs tournaments, keeps Elo ratings and serves the API.
- **The viewer is plain HTML, CSS and JavaScript.** No build step: open a replay and watch it play out.
- **Bots can be written in any language.** They read one line of JSON per turn and answer with one line of JSON.

## Quick start

You need **Python 3.11+**, **CMake 3.20+**, **Git** and a **C++20 compiler** (GCC 11+, Clang 14+, or Visual Studio
2022 Build Tools on Windows).

```bash
git clone https://github.com/hitakshijoshi20072911/FrostLine.git
cd frostline-arena
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e "server[dev]"

arena doctor                          # checks your setup
arena build                           # compiles the engine and C++ bots, runs the engine tests
arena play pebble magpie              # plays one match in the terminal
arena serve                           # opens the web app on http://127.0.0.1:8000
```

Prefer containers? `docker compose up --build` builds everything and serves the app on port 8000.

## Troubleshooting

**`arena build` fails because there is no C++ compiler (Windows).** Install Visual Studio 2022 Build Tools and tick
the **Desktop development with C++** workload. Open a new terminal, then run `arena doctor`. CMake finds the compiler
even when `cl` is not on your PATH, so a compiler warning from `arena doctor` is fine.

**`python` is not found.** On Windows, check `py --version`. If the `py` launcher works, use `py -m venv .venv` in
place of `python -m venv .venv`. If not, reinstall Python 3.11+ from python.org, tick **Add python.exe to PATH**, then
open a new terminal.

**`arena: command not found`.** The virtual environment is not active. From the repository root, run
`source .venv/bin/activate` (macOS, Linux, Git Bash), `.venv\Scripts\Activate.ps1` (PowerShell) or
`.venv\Scripts\activate` (cmd), then run `pip install -e "server[dev]"` if you have not already.

**Port 8000 is already in use.** Run `arena serve --port 8001` and open <http://127.0.0.1:8001>.

## How a match works

1. The engine starts both bots and sends each an `init` message with the map.
2. Every turn, both bots get the full game state and have 300 ms to reply with orders: move each unit N, E, S, W or
   STAY, and optionally spawn a new unit.
3. Units claim the tiles they stand on. Where opposing units meet, the bigger group wins. Walking onto the enemy base
   is fatal.
4. Owned crystals pay energy every turn. 10 energy buys a new unit.
5. After 300 turns, the player with more tiles wins.

The full rules are in [docs/RULES.md](docs/RULES.md) and the message format in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Write your first bot

```bash
arena new-bot frostbite               # copies the Python starter to bots/community/frostbite
arena play frostbite drifter          # try it
arena check frostbite                 # the same checks CI runs on your pull request
```

A complete bot is about 30 lines. Read [docs/WRITING_A_BOT.md](docs/WRITING_A_BOT.md) for a walkthrough, or start
from [bots/starter-python/bot.py](bots/starter-python/bot.py) or [bots/starter-cpp/bot.cpp](bots/starter-cpp/bot.cpp).

## What lives where

| Folder | What it is | Language |
| --- | --- | --- |
| [engine/](engine/) | Rules, referee, bot processes, replay writer, unit tests | C++20 |
| [server/](server/) | `arena` CLI, FastAPI app, ratings, avatar pixelator, tests | Python |
| [web/](web/) | Battle viewer, leaderboard, avatar studio | HTML, CSS, JS |
| [bots/](bots/) | Starter bots, reference bots, community bots, Python SDK | Any |
| [maps/](maps/) | Map files, drawn as text | JSON |
| [assets/](assets/) | Pixel-art avatars, tiles and effects | PNG |
| [protocol/](protocol/) | JSON Schemas for every message and the replay format | JSON Schema |
| [docs/](docs/) | Rules, protocol, architecture, guides | Markdown |

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how the pieces fit together.

## Commands

| Command | What it does |
| --- | --- |
| `arena doctor` | Checks Python, CMake, compiler and engine |
| `arena build [--debug]` | Configures and builds with CMake, then runs the engine tests |
| `arena list` | Lists bots, maps and avatars |
| `arena play A B [--map M] [--seed N]` | Plays one match and saves the replay |
| `arena check [BOT ...]` | Validates maps and runs bots through a short gauntlet |
| `arena tournament` | Rated round robin between all bots |
| `arena new-bot NAME [--lang cpp]` | Scaffolds a new bot |
| `arena serve` | Runs the web app and API (docs at `/docs`) |

## Contributing

Contributions of every size are welcome: a bot, a map, an avatar, a bug fix, an engine feature.

1. Read [CONTRIBUTING.md](CONTRIBUTING.md), then pick an issue labelled `good first issue`.
2. Browse the [open issues](https://github.com/hitakshijoshi20072911/FrostLine/issues) for the roadmap, or suggest an idea with the Feature idea form.
3. Using AI tools? Read [AI_POLICY.md](AI_POLICY.md) first.

Be kind: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Found a security problem? See [SECURITY.md](SECURITY.md).

## License

Code is under the [MIT License](LICENSE). Pixel art in `assets/` is under CC BY 4.0; fonts in `web/fonts/` are under the
SIL Open Font License. See [assets/CREDITS.md](assets/CREDITS.md).
