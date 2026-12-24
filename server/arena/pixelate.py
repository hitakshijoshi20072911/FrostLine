"""Turns an uploaded picture into a pixel-art avatar that matches the built-in sprites.

Pipeline: square crop -> contrast-weighted shrink -> cut out the background ->
snap colours to the game's natural palette -> draw a 1px dark outline.
Images are tiny (16-32 px), so plain Pillow pixel access is fast enough.
"""

from __future__ import annotations

import io
from collections import deque

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

SIZES = (16, 24, 32)
MAX_SOURCE_PIXELS = 4096 * 4096  # refuse decompression bombs early
DETAIL = 8  # source samples per sprite pixel, along each axis

OUTLINE = (43, 36, 33)
# Natural colours shared with the built-in art (see assets/palette.json).
PALETTE: list[tuple[int, int, int]] = [
    (43, 36, 33),
    (74, 59, 51),
    (61, 74, 62),
    (110, 84, 67),
    (143, 107, 79),
    (176, 136, 98),
    (209, 176, 138),
    (79, 107, 69),
    (111, 143, 85),
    (155, 176, 114),
    (52, 80, 107),
    (79, 122, 148),
    (127, 166, 189),
    (182, 208, 221),
    (142, 59, 46),
    (181, 96, 60),
    (217, 140, 95),
    (232, 180, 138),
    (201, 162, 74),
    (230, 207, 134),
    (237, 242, 239),
    (204, 214, 211),
    (158, 164, 161),
    (106, 113, 112),
    (201, 123, 123),
    (229, 179, 168),
]

Rgba = tuple[int, int, int, int]
Grid = list[list[Rgba]]
CLEAR: Rgba = (0, 0, 0, 0)


class AvatarError(ValueError):
    """The upload is not a usable image. The message is shown to the user."""


def _distance(a: Rgba, b: Rgba) -> float:
    return float(sum((x - y) ** 2 for x, y in zip(a[:3], b[:3], strict=True)) ** 0.5)


def _palette_image() -> Image.Image:
    flat = [channel for colour in PALETTE for channel in colour]
    flat += flat[-3:] * (256 - len(PALETTE))
    image = Image.new("P", (1, 1))
    image.putpalette(flat)
    return image


def _grid(image: Image.Image) -> Grid:
    """Pixels as rows of RGBA tuples: simple to reason about at avatar sizes."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    data = rgba.tobytes()
    rows: Grid = []
    for y in range(height):
        row: list[Rgba] = []
        for x in range(width):
            i = (y * width + x) * 4
            row.append((data[i], data[i + 1], data[i + 2], data[i + 3]))
        rows.append(row)
    return rows


def _load(data: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
        if image.width * image.height > MAX_SOURCE_PIXELS:
            raise AvatarError("image is too large; use one under 4096 x 4096 pixels")
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise AvatarError("could not read the file as an image (PNG, JPEG or WebP)") from exc
    return ImageOps.exif_transpose(image).convert("RGBA")


def _square(image: Image.Image) -> Image.Image:
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    return image.crop((left, top, left + side, top + side))


def _shrink(image: Image.Image, inner: int) -> Image.Image:
    """Downscale that favours pixels unlike their surroundings, so eyes are not averaged away."""
    big = image.convert("RGB").resize((inner * DETAIL, inner * DETAIL), Image.Resampling.BOX)
    guide = big.resize((inner, inner), Image.Resampling.BOX).filter(ImageFilter.SMOOTH)
    source, reference = _grid(big), _grid(guide)
    out = Image.new("RGB", (inner, inner))
    for y in range(inner):
        for x in range(inner):
            block = [
                p for row in source[y * DETAIL : (y + 1) * DETAIL] for p in row[x * DETAIL : (x + 1) * DETAIL]
            ]
            weights = [_distance(p, reference[y][x]) for p in block]
            total = sum(weights)
            if total:
                red, green, blue = (
                    round(sum(w * p[c] for w, p in zip(weights, block, strict=True)) / total)
                    for c in range(3)
                )
                out.putpixel((x, y), (red, green, blue))
            else:
                out.putpixel((x, y), reference[y][x][:3])
    return out


def _background_mask(grid: Grid) -> list[list[bool]]:
    """True where a pixel is background: transparent, or similar to the border and connected to it."""
    size = len(grid)
    if any(pixel[3] < 128 for row in grid for pixel in row):
        return [[pixel[3] < 128 for pixel in row] for row in grid]

    edge = [(x, y) for x in range(size) for y in range(size) if x in (0, size - 1) or y in (0, size - 1)]
    border = [grid[y][x] for x, y in edge]
    channels = list(zip(*border, strict=True))
    median = tuple(sorted(c)[len(c) // 2] for c in channels)
    reference: Rgba = (median[0], median[1], median[2], 255)

    mask = [[False] * size for _ in range(size)]
    queue = deque(edge)
    while queue:
        x, y = queue.popleft()
        if mask[y][x] or _distance(grid[y][x], reference) > 48:
            continue
        mask[y][x] = True
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < size and 0 <= ny < size and not mask[ny][nx]:
                queue.append((nx, ny))
    return mask


def _round_mask(size: int) -> list[list[bool]]:
    """Background mask that keeps a disc: used for busy photos with no clear background."""
    centre = (size - 1) / 2
    return [
        [((x - centre) ** 2 + (y - centre) ** 2) ** 0.5 > size / 2 for x in range(size)] for y in range(size)
    ]


def pixelate(data: bytes, size: int = 24) -> Image.Image:
    """Returns a size x size RGBA sprite. Raises AvatarError for unusable input."""
    if size not in SIZES:
        raise AvatarError(f"size must be one of {SIZES}")
    inner = size - 2  # leave a 1px ring for the outline
    square = _square(_load(data))
    small = square.resize((inner, inner), Image.Resampling.BOX)

    mask = _background_mask(_grid(small))
    opaque = sum(not cell for row in mask for cell in row)
    if opaque > 0.92 * inner * inner or opaque < 0.15 * inner * inner:
        mask = _round_mask(inner)

    quantized = _shrink(square, inner).quantize(palette=_palette_image(), dither=Image.Dither.NONE)
    colours = _grid(quantized)
    flat_colours = _grid(small.convert("RGB").quantize(palette=_palette_image(), dither=Image.Dither.NONE))
    sprite: Grid = [[CLEAR] * size for _ in range(size)]
    for y in range(inner):
        for x in range(inner):
            if not mask[y][x]:
                # Cells on the silhouette blend with the background, which contrast weighting exaggerates.
                rim = any(
                    mask[ny][nx]
                    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                    if 0 <= nx < inner and 0 <= ny < inner
                )
                sprite[y + 1][x + 1] = flat_colours[y][x] if rim else colours[y][x]

    # Outline: any transparent pixel touching an opaque one becomes dark ink.
    solid = {(x, y) for y in range(size) for x in range(size) if sprite[y][x][3] == 255}
    for y in range(size):
        for x in range(size):
            if (x, y) not in solid and any(
                (x + dx, y + dy) in solid for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            ):
                sprite[y][x] = (*OUTLINE, 255)

    flat = bytes(channel for row in sprite for pixel in row for channel in pixel)
    return Image.frombytes("RGBA", (size, size), flat)


def to_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
