import io

import pytest
from PIL import Image, ImageDraw

from arena.pixelate import OUTLINE, PALETTE, AvatarError, pixelate


def png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def blob_on_plain_background() -> bytes:
    image = Image.new("RGB", (300, 200), (200, 220, 235))
    ImageDraw.Draw(image).ellipse((90, 40, 210, 160), fill=(80, 130, 60))
    return png_bytes(image)


@pytest.mark.parametrize("size", [16, 24, 32])
def test_output_has_requested_size(blob_on_plain_background: bytes, size: int) -> None:
    sprite = pixelate(blob_on_plain_background, size)
    assert sprite.size == (size, size)
    assert sprite.mode == "RGBA"


def test_plain_background_is_cut_out_and_outlined(blob_on_plain_background: bytes) -> None:
    sprite = pixelate(blob_on_plain_background, 24)
    px = sprite.load()
    assert px[0, 0][3] == 0, "corners should be transparent"
    assert px[12, 12][3] == 255, "the subject should stay opaque"
    assert any(px[x, 12][:3] == OUTLINE for x in range(24)), "the subject should get an ink outline"


def test_colours_come_from_the_palette(blob_on_plain_background: bytes) -> None:
    sprite = pixelate(blob_on_plain_background, 24)
    allowed = set(PALETTE)
    px = sprite.load()
    used = {px[x, y][:3] for x in range(24) for y in range(24) if px[x, y][3] == 255}
    assert used <= allowed


def test_full_bleed_photo_becomes_a_round_token() -> None:
    noisy = Image.effect_noise((64, 64), 80).convert("RGB")
    sprite = pixelate(png_bytes(noisy), 24)
    assert sprite.load()[0, 0][3] == 0


def test_small_dark_eyes_survive_at_24px() -> None:
    image = Image.new("RGB", (300, 300), (200, 220, 235))
    draw = ImageDraw.Draw(image)
    draw.ellipse((50, 40, 250, 270), fill=(232, 180, 138))
    for x in (110, 190):
        draw.ellipse((x - 5, 122, x + 5, 132), fill=(20, 20, 20))

    px = pixelate(png_bytes(image), 24).load()

    for columns in (range(7, 12), range(13, 18)):
        assert any(sum(px[x, y][:3]) < 300 for x in columns for y in range(8, 14)), "an eye was lost"


def test_non_images_are_rejected() -> None:
    with pytest.raises(AvatarError, match="could not read"):
        pixelate(b"definitely not a picture")


def test_unknown_size_is_rejected(blob_on_plain_background: bytes) -> None:
    with pytest.raises(AvatarError, match="size must be"):
        pixelate(blob_on_plain_background, 20)
