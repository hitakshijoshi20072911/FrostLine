from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from arena import cli


def test_play_help_documents_open_flag(capsys) -> None:
    parser = cli.build_parser()
    try:
        parser.parse_args(["play", "--help"])
    except SystemExit as exc:
        assert exc.code == 0
    out = capsys.readouterr().out
    assert "--open" in out


def test_play_open_flag_opens_watch_url(tmp_path) -> None:
    record = SimpleNamespace(
        id="match-123",
        bot_a="pebble",
        bot_b="drifter",
        avatar_a="avatars/pebble.png",
        avatar_b="avatars/drifter.png",
        map_slug="first-snow",
        seed=42,
        turns=10,
        winner=0,
        reason="score",
        score_a=5,
        score_b=3,
        faults=[],
    )
    fake_arena = MagicMock()
    fake_arena.play.return_value = record
    fake_arena.bot.side_effect = lambda name: SimpleNamespace(display_name=name.title())
    settings = SimpleNamespace(root=tmp_path, replays_dir=tmp_path / "replays")

    args = cli.build_parser().parse_args(["play", "pebble", "drifter", "--open"])
    with (
        patch.object(cli, "_arena", return_value=fake_arena),
        patch.object(cli.webbrowser, "open") as mock_open,
    ):
        rc = cli.cmd_play(settings, args)

    assert rc == 0
    mock_open.assert_called_once_with("http://127.0.0.1:8000/#/watch/match-123")


def test_play_without_open_flag_does_not_open_browser(tmp_path) -> None:
    record = SimpleNamespace(
        id="match-456",
        bot_a="pebble",
        bot_b="drifter",
        avatar_a="avatars/pebble.png",
        avatar_b="avatars/drifter.png",
        map_slug="first-snow",
        seed=7,
        turns=10,
        winner=None,
        reason="turn_limit",
        score_a=2,
        score_b=2,
        faults=[],
    )
    fake_arena = MagicMock()
    fake_arena.play.return_value = record
    fake_arena.bot.side_effect = lambda name: SimpleNamespace(display_name=name.title())
    settings = SimpleNamespace(root=tmp_path, replays_dir=tmp_path / "replays")

    args = cli.build_parser().parse_args(["play", "pebble", "drifter"])
    with (
        patch.object(cli, "_arena", return_value=fake_arena),
        patch.object(cli.webbrowser, "open") as mock_open,
    ):
        rc = cli.cmd_play(settings, args)

    assert rc == 0
    mock_open.assert_not_called()
