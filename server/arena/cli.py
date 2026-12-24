"""The `arena` command: build, play, check and serve from one place on any OS.

arena doctor                      check your setup
arena build                       compile the engine and C++ bots (needs CMake + a C++20 compiler)
arena list                        bots, maps and avatars
arena play pebble drifter         play one match and save the replay
arena check [BOT ...]             validate maps and run bots through a short gauntlet
arena tournament                  rated round robin between all bots
arena new-bot NAME [--lang cpp]   scaffold a bot in bots/community/NAME
arena serve                       start the web app on http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import getpass
import json
import re
import shutil
import subprocess
import sys
import uuid
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path

from arena import __version__, engine
from arena.config import Settings, load_settings
from arena.db import Database
from arena.registry import BOT_NAME, BotInfo, MapInfo, discover_avatars, discover_bots, discover_maps
from arena.services import Arena, ArenaError

GAUNTLET = ("drifter", "pebble")  # opponents every bot must survive in `arena check`
GAUNTLET_MAP = "first-snow"
GAUNTLET_TURNS = 120


def _ok(msg: str) -> None:
    print(f"  [ok]   {msg}")


def _fail(msg: str) -> None:
    print(f"  [fail] {msg}")


def _warn(msg: str) -> None:
    print(f"  [warn] {msg}")


def _shown(settings: Settings, path: Path) -> str:
    """Path relative to the repo when it is inside it, absolute otherwise."""
    try:
        return str(path.relative_to(settings.root))
    except ValueError:
        return str(path)


def _arena(settings: Settings) -> Arena:
    settings.ensure_data_dirs()
    db = Database(settings.database_url)
    db.create_all()
    return Arena(settings, db)


def _run(cmd: Sequence[str | Path]) -> None:
    printable = " ".join(str(c) for c in cmd)
    print(f"$ {printable}")
    subprocess.run([str(c) for c in cmd], check=True)


# --- commands ----------------------------------------------------------------


def cmd_doctor(settings: Settings, _: argparse.Namespace) -> int:
    print("Frostline Arena doctor")
    healthy = True
    _ok(f"Python {sys.version.split()[0]} ({sys.executable})")

    for tool, why in (("cmake", "builds the engine"), ("git", "fetches the reproc dependency")):
        path = shutil.which(tool)
        if path:
            _ok(f"{tool} found ({path})")
        else:
            _fail(f"{tool} not found on PATH: {why}")
            healthy = False
    compilers = [c for c in ("c++", "g++", "clang++", "cl") if shutil.which(c)]
    if compilers:
        _ok(f"C++ compiler found ({', '.join(compilers)})")
    else:
        _warn("no C++ compiler on PATH (on Windows, CMake can still find Visual Studio Build Tools)")

    version = engine.engine_version(settings)
    if version:
        _ok(f"engine {version} at {_shown(settings, settings.engine_path)}")
    else:
        _fail("engine not built yet: run `arena build`")
        healthy = False

    bots, problems = discover_bots(settings)
    _ok(f"{len(bots)} bots: {', '.join(sorted(bots))}")
    for problem in problems:
        _fail(problem)
    for bot in bots.values():
        if not bot.available:
            _warn(f"{bot.name}: {bot.unavailable_reason}")
    _ok(f"{len(discover_maps(settings))} maps, {len(discover_avatars(settings))} avatars")
    print("\nAll good. Try: arena play pebble drifter" if healthy else "\nFix the [fail] lines above first.")
    return 0 if healthy else 1


def cmd_build(settings: Settings, args: argparse.Namespace) -> int:
    cmake = shutil.which("cmake")
    if not cmake:
        _fail("cmake not found. Install CMake 3.20+ and a C++20 compiler (see README).")
        return 1
    config = "Debug" if args.debug else "Release"
    build_dir = settings.root / "build"
    configure: list[str | Path] = [
        cmake,
        "-S",
        settings.root,
        "-B",
        build_dir,
        f"-DCMAKE_BUILD_TYPE={config}",
    ]
    if args.generator:
        configure += ["-G", args.generator]
    try:
        _run(configure)
        _run([cmake, "--build", build_dir, "--config", config, "--parallel"])
        if not args.skip_tests:
            ctest = shutil.which("ctest") or "ctest"
            _run([ctest, "--test-dir", build_dir, "-C", config, "--output-on-failure"])
    except subprocess.CalledProcessError as exc:
        _fail(f"build step failed with exit code {exc.returncode}")
        return 1
    _ok(f"engine ready at {settings.engine_path}")
    return 0


def cmd_list(settings: Settings, args: argparse.Namespace) -> int:
    bots, problems = discover_bots(settings)
    maps = discover_maps(settings)
    avatars = discover_avatars(settings)
    if args.json:
        payload = {
            "bots": [
                {
                    "name": bot.name,
                    "display_name": bot.display_name,
                    "author": bot.author,
                    "category": bot.category,
                    "language": bot.language,
                    "description": bot.description,
                    "avatar": bot.avatar,
                    "available": bot.available,
                    "unavailable_reason": bot.unavailable_reason,
                }
                for bot in sorted(bots.values(), key=lambda b: (b.category, b.name))
            ],
            "maps": [
                {
                    "slug": m.slug,
                    "name": m.name,
                    "author": m.author,
                    "description": m.description,
                    "width": m.width,
                    "height": m.height,
                }
                for m in maps.values()
            ],
            "avatars": [
                {
                    "id": avatar.id,
                    "name": avatar.name,
                    "kind": avatar.kind,
                }
                for avatar in avatars.values()
            ],
            "problems": problems,
        }
        print(json.dumps(payload, indent=2))
        return 0
    print("Bots")
    for bot in sorted(bots.values(), key=lambda b: (b.category, b.name)):
        note = "" if bot.available else f"  ({bot.unavailable_reason})"
        print(f"  {bot.name:<12} {bot.category:<10} {bot.language:<7} {bot.description}{note}")
    for problem in problems:
        _fail(problem)
    print("\nMaps")
    for m in maps.values():
        print(f"  {m.slug:<14} {m.width}x{m.height:<4} {m.description}")
    print("\nAvatars")
    print("  " + ", ".join(avatars))
    return 0


def _side_label(bot: BotInfo, avatar: str) -> str:
    return f"{bot.display_name} ({avatar.split('/')[-1]})"


def cmd_play(settings: Settings, args: argparse.Namespace) -> int:
    arena = _arena(settings)
    try:
        record = arena.play(
            args.bot_a,
            args.bot_b,
            args.map,
            seed=args.seed,
            rated=args.rated,
            max_turns=args.turns,
        )
    except (ArenaError, engine.EngineError) as exc:
        _fail(str(exc))
        return 1

    a, b = arena.bot(record.bot_a), arena.bot(record.bot_b)
    print(f"\n  {_side_label(a, record.avatar_a)}  vs  {_side_label(b, record.avatar_b)}")
    print(f"  map {record.map_slug}, seed {record.seed}, {record.turns} turns")
    if record.winner is None:
        print(f"  Result: draw ({record.reason})  {record.score_a} - {record.score_b}")
    else:
        winner = (a, b)[record.winner]
        print(f"  Winner: {winner.display_name} by {record.reason}  {record.score_a} - {record.score_b}")
    for fault in record.faults:
        _warn(f"player {fault['player']} turn {fault['turn']}: {fault['kind']}: {fault['detail']}")
    print(f"  Replay: {_shown(settings, settings.replays_dir / f'{record.id}.json')}")
    watch_url = f"http://127.0.0.1:8000/#/watch/{record.id}"
    print(f"  Watch:  {watch_url}   (server: arena serve)\n")
    if getattr(args, "open", False):
        webbrowser.open(watch_url)
    return 0


def cmd_check(settings: Settings, args: argparse.Namespace) -> int:
    healthy = True
    print("Maps")
    map_paths = sorted(settings.maps_dir.glob("*.json"))
    try:
        for result in engine.validate_maps(settings, map_paths):
            name = Path(result["file"]).name
            if result["ok"]:
                _ok(f"{name}: {result['name']} ({result['width']}x{result['height']})")
            else:
                healthy = False
                for error in result["errors"]:
                    _fail(f"{name}: {error}")
    except engine.EngineError as exc:
        _fail(str(exc))
        return 1
    if args.maps_only:
        return 0 if healthy else 1

    print("\nBots")
    bots, problems = discover_bots(settings)
    for problem in problems:
        _fail(problem)
        healthy = False
    targets = args.bots or sorted(bots)
    game_map = discover_maps(settings)[GAUNTLET_MAP]
    for name in targets:
        bot = bots.get(name)
        if bot is None:
            _fail(f"{name}: no such bot (see `arena list`)")
            healthy = False
            continue
        if not bot.available:
            _fail(f"{name}: {bot.unavailable_reason}")
            healthy = False
            continue
        healthy &= _gauntlet(settings, bot, bots, game_map)
    print("\nAll checks passed." if healthy else "\nSome checks failed.")
    return 0 if healthy else 1


def _gauntlet(settings: Settings, bot: BotInfo, bots: dict[str, BotInfo], game_map: MapInfo) -> bool:
    """Plays short matches from both sides against the gauntlet; the bot must never fault."""
    passed = True
    for opponent_name in GAUNTLET:
        opponent = bots.get(opponent_name)
        if opponent is None or opponent.name == bot.name:
            continue
        for side in (0, 1):
            pair = (bot, opponent) if side == 0 else (opponent, bot)
            match_id = f"check{uuid.uuid4().hex[:12]}"
            result = engine.run_match(
                settings,
                pair,
                game_map,
                match_id=match_id,
                seed=side + 1,
                avatars=(pair[0].avatar, pair[1].avatar),
                max_turns=GAUNTLET_TURNS,
                save_replay=False,
            )
            own = [f for f in result.faults if f["player"] == side]
            label = f"{bot.name} as player {side} vs {opponent.name}"
            if own:
                passed = False
                first = own[0]
                _fail(f"{label}: {len(own)} fault(s), first at turn {first['turn']}: {first['detail']}")
                _fail(f"stderr log: {settings.logs_dir / match_id}")
            else:
                _ok(f"{label}: no faults, score {result.scores[side]} - {result.scores[1 - side]}")
    return passed


def cmd_tournament(settings: Settings, args: argparse.Namespace) -> int:
    arena = _arena(settings)
    names = args.bots or sorted(name for name, bot in arena.bots().items() if bot.available)
    maps = args.maps or sorted(arena.maps())
    games = len(names) * (len(names) - 1) * len(maps)
    print(f"Round robin: {len(names)} bots x {len(maps)} maps, both sides = {games} matches")
    try:
        arena.round_robin(names, maps, seed=args.seed, max_turns=args.turns)
    except (ArenaError, engine.EngineError) as exc:
        _fail(str(exc))
        return 1
    print(f"\n  {'#':>2}  {'bot':<12} {'rating':>7}  {'W':>3} {'L':>3} {'D':>3}")
    for rank, s in enumerate(arena.leaderboard(), start=1):
        print(f"  {rank:>2}  {s.bot.name:<12} {s.rating:>7.1f}  {s.wins:>3} {s.losses:>3} {s.draws:>3}")
    return 0


def cmd_new_bot(settings: Settings, args: argparse.Namespace) -> int:
    name = args.name.lower()
    if not BOT_NAME.match(name):
        _fail("name must be 2-32 characters of a-z, 0-9, '-' or '_'")
        return 1
    if name in discover_bots(settings)[0]:
        _fail(f"a bot called {name!r} already exists")
        return 1
    target = settings.bots_dir / "community" / name
    if target.exists():
        _fail(f"{target.relative_to(settings.root)} already exists")
        return 1

    template = settings.bots_dir / ("starter-cpp" if args.lang == "cpp" else "starter-python")
    template_name = "ironclad" if args.lang == "cpp" else "pebble"
    shutil.copytree(template, target)
    author = _git_user() or getpass.getuser()
    target_slug = re.sub(r"[^a-z0-9_]", "_", name)

    manifest = (target / "bot.toml").read_text(encoding="utf-8")
    manifest = re.sub(r'^name = ".*"$', f'name = "{name}"', manifest, flags=re.M)
    manifest = re.sub(
        r'^display_name = ".*"$', f'display_name = "{name.replace("-", " ").title()}"', manifest, flags=re.M
    )
    manifest = re.sub(r'^author = ".*"$', f'author = "{author}"', manifest, flags=re.M)
    manifest = re.sub(
        r'^description = ".*"$',
        'description = "Describe your strategy in one sentence."',
        manifest,
        flags=re.M,
    )
    if args.lang == "cpp":
        manifest = re.sub(r'^binary = "[^"]*"', f'binary = "{target_slug}"', manifest, flags=re.M)
        cmake = (target / "CMakeLists.txt").read_text(encoding="utf-8").replace(template_name, target_slug)
        (target / "CMakeLists.txt").write_text(cmake, encoding="utf-8")
    (target / "bot.toml").write_text(manifest, encoding="utf-8")

    source = target / ("bot.cpp" if args.lang == "cpp" else "bot.py")
    source.write_text(
        source.read_text(encoding="utf-8").replace(f'"{template_name}"', f'"{name}"'), encoding="utf-8"
    )

    rel = target.relative_to(settings.root)
    _ok(f"created {rel}")
    print(f"\nNext: edit {rel / source.name}, then")
    if args.lang == "cpp":
        print("  arena build")
    print(f"  arena play {name} drifter\n  arena check {name}")
    return 0


def _git_user() -> str | None:
    try:
        out = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=False)
    except OSError:
        return None
    return out.stdout.strip() or None


def cmd_serve(settings: Settings, args: argparse.Namespace) -> int:
    import uvicorn

    if not settings.engine_path.is_file():
        _warn("engine not built: the site will load, but matches will fail until you run `arena build`")
    print(f"Frostline Arena on http://{args.host}:{args.port}  (API docs at /docs)")
    uvicorn.run("arena.app:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)
    return 0


# --- argument parsing ----------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="arena", description="Frostline Arena command line")
    parser.add_argument("--version", action="version", version=f"frostline-arena {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(
        name: str, handler: Callable[[Settings, argparse.Namespace], int], help_text: str
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text, description=help_text)
        p.set_defaults(handler=handler)
        return p

    add("doctor", cmd_doctor, "check that your machine can build and run the arena")

    p = add("build", cmd_build, "compile the engine and C++ bots with CMake, then run the engine tests")
    p.add_argument("--debug", action="store_true", help="debug build instead of release")
    p.add_argument("--skip-tests", action="store_true", help="do not run ctest after building")
    p.add_argument("--generator", help='CMake generator, e.g. "MinGW Makefiles" or "Ninja"')

    p = add("list", cmd_list, "list bots, maps and avatars")
    p.add_argument("--json", action="store_true", help="output as JSON")

    p = add("play", cmd_play, "play one match and save its replay")
    p.add_argument("bot_a")
    p.add_argument("bot_b")
    p.add_argument("--map", default=GAUNTLET_MAP, help="map slug (default: first-snow)")
    p.add_argument("--seed", type=int, help="match seed (random if omitted)")
    p.add_argument("--turns", type=int, help="override the number of turns")
    p.add_argument("--rated", action="store_true", help="update the leaderboard with this result")
    p.add_argument("--open", action="store_true", help="open the Watch link in your web browser")

    p = add("check", cmd_check, "validate maps and run bots through a short gauntlet (used by CI)")
    p.add_argument("bots", nargs="*", help="bot names (default: all)")
    p.add_argument("--maps-only", action="store_true", help="only validate maps")

    p = add("tournament", cmd_tournament, "rated round robin; updates the leaderboard")
    p.add_argument("--bots", nargs="+", help="bot names (default: all available)")
    p.add_argument("--maps", nargs="+", help="map slugs (default: all)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--turns", type=int, help="override the number of turns")

    p = add("new-bot", cmd_new_bot, "scaffold a new bot from a starter")
    p.add_argument("name")
    p.add_argument("--lang", choices=("python", "cpp"), default="python")

    p = add("serve", cmd_serve, "start the web app and API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handler: Callable[[Settings, argparse.Namespace], int] = args.handler
    return handler(load_settings(), args)


if __name__ == "__main__":
    raise SystemExit(main())
