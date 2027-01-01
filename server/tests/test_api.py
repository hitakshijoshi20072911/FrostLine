"""HTTP API tests through FastAPI's TestClient."""

import dataclasses
import io
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from arena.app import create_app
from arena.config import Settings
from tests.conftest import needs_engine


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def image_upload() -> dict[str, tuple[str, bytes, str]]:
    image = Image.new("RGB", (120, 120), (220, 230, 240))
    image.paste((150, 80, 40), (30, 30, 90, 90))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return {"file": ("square.png", buffer.getvalue(), "image/png")}


def test_health(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["bots"] >= 5
    assert body["maps"] >= 3


def test_catalog_endpoints(client: TestClient) -> None:
    bots = client.get("/api/bots").json()
    assert {b["name"] for b in bots} >= {"pebble", "magpie"}
    assert client.get("/api/bots/pebble").json()["language"] == "python"
    assert client.get("/api/bots/nobody").status_code == 404
    maps = client.get("/api/maps").json()
    assert any(m["slug"] == "first-snow" and len(m["rows"]) == 16 for m in maps)
    assert any(a["id"] == "builtin/yak" for a in client.get("/api/avatars").json())


def test_web_app_and_assets_are_served(client: TestClient) -> None:
    assert "Frostline Arena" in client.get("/").text
    assert client.get("/assets/tiles/crystal.png").headers["content-type"] == "image/png"


def test_avatar_preview_and_upload(client: TestClient, settings: Settings) -> None:
    preview = client.post("/api/avatars/preview", files=image_upload(), data={"size": "16"})
    assert preview.status_code == 200
    assert Image.open(io.BytesIO(preview.content)).size == (16, 16)

    saved = client.post("/api/avatars", files=image_upload(), data={"name": "Rusty Square"})
    assert saved.status_code == 201
    avatar = saved.json()
    assert avatar["kind"] == "uploads"
    assert avatar["name"] == "Rusty Square"
    assert client.get(avatar["url"]).status_code == 200
    assert any(settings.upload_dir.glob("rusty-square-*.png"))


def test_bad_uploads_are_rejected(client: TestClient) -> None:
    not_image = {"file": ("notes.txt", b"hello", "text/plain")}
    assert client.post("/api/avatars/preview", files=not_image).status_code == 422
    assert client.post("/api/avatars/preview", files=image_upload(), data={"size": "20"}).status_code == 422
    assert client.post("/api/avatars", files=image_upload(), data={"name": ""}).status_code == 422


def test_uploads_can_be_disabled(settings: Settings) -> None:
    locked = dataclasses.replace(settings, allow_uploads=False)
    with TestClient(create_app(locked)) as client:
        assert client.post("/api/avatars/preview", files=image_upload()).status_code == 403


def test_unknown_references_are_rejected(client: TestClient) -> None:
    body = {"bot_a": "pebble", "bot_b": "ghost", "map": "first-snow"}
    response = client.post("/api/matches", json=body)
    assert response.status_code == 422
    assert "ghost" in response.json()["detail"]
    assert client.get("/api/matches/doesnotexist").status_code == 404
    assert client.get("/api/matches/../../etc/replay").status_code == 404


@needs_engine
def test_match_lifecycle(client: TestClient) -> None:
    created = client.post(
        "/api/matches",
        json={
            "bot_a": "pebble",
            "bot_b": "drifter",
            "map": "first-snow",
            "seed": 4,
            "avatar_b": "builtin/wolf",
        },
    )
    assert created.status_code == 201, created.text
    match = created.json()
    assert match["avatar_b"] == "builtin/wolf"
    assert match["turns"] == 300

    assert client.get(f"/api/matches/{match['id']}").json()["seed"] == 4
    replay = client.get(match["replay_url"]).json()
    assert replay["players"][1]["meta"]["avatar"] == "builtin/wolf"
    assert client.get("/api/matches").json()[0]["id"] == match["id"]

    board = {row["name"]: row for row in client.get("/api/leaderboard").json()}
    assert board["pebble"]["games"] == 1
    assert board["pebble"]["rating"] != board["drifter"]["rating"]


@needs_engine
def test_bot_stats(client: TestClient) -> None:
    for seed in (1, 2):
        response = client.post(
            "/api/matches",
            json={"bot_a": "pebble", "bot_b": "drifter", "map": "first-snow", "seed": seed},
        )
        assert response.status_code == 201, response.text

    stats = client.get("/api/bots/pebble/stats").json()
    assert stats["name"] == "pebble"
    assert stats["games"] == 2
    assert stats["wins"] + stats["losses"] + stats["draws"] == 2
    assert "first-snow" in stats["win_rate_per_map"]
    assert stats["average_final_score"] >= 0
    assert client.get("/api/bots/nobody/stats").status_code == 404
