"""Read-only catalog (bots, maps, avatars) plus avatar uploads."""

from __future__ import annotations

import hashlib
import re
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from arena import engine
from arena.pixelate import SIZES, AvatarError, pixelate, to_png
from arena.registry import discover_avatars
from arena.routes import get_arena
from arena.schemas import AvatarOut, BotOut, BotStatsOut, HealthOut, MapOut
from arena.services import Arena

router = APIRouter()
ArenaDep = Annotated[Arena, Depends(get_arena)]


@router.get("/health", response_model=HealthOut)
def health(arena: ArenaDep) -> HealthOut:
    return HealthOut(
        status="ok",
        engine=engine.engine_version(arena.settings),
        bots=len(arena.bots()),
        maps=len(arena.maps()),
        avatars=len(arena.avatars()),
        uploads_enabled=arena.settings.allow_uploads,
    )


@router.get("/bots", response_model=list[BotOut])
def list_bots(arena: ArenaDep) -> list[BotOut]:
    return [BotOut.from_standing(s) for s in arena.leaderboard()]


@router.get("/bots/{name}", response_model=BotOut)
def get_bot(name: str, arena: ArenaDep) -> BotOut:
    for standing in arena.leaderboard():
        if standing.bot.name == name:
            return BotOut.from_standing(standing)
    raise HTTPException(404, f"unknown bot {name!r}")


@router.get("/bots/{name}/stats", response_model=BotStatsOut)
def bot_stats(name: str, arena: ArenaDep) -> BotStatsOut:
    """Aggregated win rates, scores and fault counts for one bot."""
    if name not in arena.bots():
        raise HTTPException(404, f"unknown bot {name!r}")
    return BotStatsOut(**arena.bot_stats(name))


@router.get("/maps", response_model=list[MapOut])
def list_maps(arena: ArenaDep) -> list[MapOut]:
    return [MapOut.from_info(m) for m in arena.maps().values()]


@router.get("/avatars", response_model=list[AvatarOut])
def list_avatars(arena: ArenaDep) -> list[AvatarOut]:
    return [AvatarOut.from_info(a) for a in arena.avatars().values()]


async def _read_upload(arena: Arena, file: UploadFile) -> bytes:
    if not arena.settings.allow_uploads:
        raise HTTPException(403, "avatar uploads are disabled on this server")
    limit = arena.settings.max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"image must be under {limit // (1024 * 1024)} MB")
    return data


def _check_size(size: int) -> None:
    if size not in SIZES:
        raise HTTPException(422, f"size must be one of {list(SIZES)}")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "avatar"


@router.post("/avatars/preview", response_class=Response, responses={200: {"content": {"image/png": {}}}})
async def preview_avatar(
    arena: ArenaDep, file: Annotated[UploadFile, File()], size: Annotated[int, Form()] = 24
) -> Response:
    """Pixelates an image without saving it, so the user can try different pictures."""
    _check_size(size)
    data = await _read_upload(arena, file)
    try:
        sprite = pixelate(data, size)
    except AvatarError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(to_png(sprite), media_type="image/png")


@router.post("/avatars", response_model=AvatarOut, status_code=201)
async def upload_avatar(
    arena: ArenaDep,
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(min_length=1, max_length=24)],
    size: Annotated[int, Form()] = 24,
) -> AvatarOut:
    """Pixelates an image and stores it in assets/avatars/uploads/ for use in matches."""
    _check_size(size)
    data = await _read_upload(arena, file)
    try:
        png = to_png(pixelate(data, size))
    except AvatarError as exc:
        raise HTTPException(422, str(exc)) from exc

    stem = f"{_slug(name)}-{hashlib.sha1(png).hexdigest()[:6]}"
    target = arena.settings.upload_dir / f"{stem}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(png)
    return AvatarOut.from_info(discover_avatars(arena.settings)[f"uploads/{stem}"])
