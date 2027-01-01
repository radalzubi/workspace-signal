"""CPU-only rendering of original deal cards from structured product facts."""

from __future__ import annotations

import re
from decimal import Decimal

import skia


def _font(size: int, bold: bool = False) -> skia.Font:
    style = skia.FontStyle.Bold() if bold else skia.FontStyle.Normal()
    manager = skia.FontMgr.RefDefault()
    for family in ("DejaVu Sans", "Arial", "Liberation Sans"):
        face = manager.matchFamilyStyle(family, style)
        if face is not None:
            return skia.Font(face, size)
    raise RuntimeError("Install DejaVu Sans or Arial to render deal cards")


def _title_lines(name: str, font: skia.Font, width: int = 780, limit: int = 4) -> list[str]:
    """Prefer word breaks. A long SKU may need a mid-word break."""
    pending = " ".join(name.split())
    lines: list[str] = []
    while pending and len(lines) < limit:
        if font.measureText(pending) <= width:
            lines.append(pending)
            break
        final = len(lines) == limit - 1
        suffix = "…" if final else ""
        length = 0
        while length < len(pending) and font.measureText(pending[: length + 1] + suffix) <= width:
            length += 1
        if length == 0:
            raise ValueError("Title width is too narrow for a character")
        split = pending.rfind(" ", 0, length + 1)
        end = split if split > 0 and not final else length
        lines.append(pending[:end].rstrip() + suffix)
        pending = pending[end:].lstrip()
    return lines


def render_card(name: str, price: Decimal, discount: Decimal, accent: str) -> bytes:
    """Render one 1000 × 1500 PNG without opening URLs or decoding input images."""
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        raise ValueError("Template accent must be #RRGGBB")
    highlight = int(accent[1:], 16)
    surface = skia.Surface(1000, 1500)
    canvas = surface.getCanvas()

    def ink(rgb: int) -> skia.Paint:
        return skia.Paint(Color=0xFF000000 | rgb, AntiAlias=True)

    def text(value: str, x: int, baseline: int, font: skia.Font, color: int) -> None:
        canvas.drawString(value, x, baseline, font, ink(color))

    def box(x: int, y: int, w: int, h: int, radius: int, color: int) -> None:
        canvas.drawRoundRect(skia.Rect.MakeXYWH(x, y, w, h), radius, radius, ink(color))

    navy, white, secondary = 0x08111F, 0xF8FAFC, 0xCBD5E1
    canvas.clear(0xFF000000 | navy)
    box(55, 55, 890, 1390, 42, 0x101C2E)
    box(110, 115, 288, 62, 31, highlight)
    text("CURRENT DEAL", 142, 157, _font(26, True), navy)
    text("Workspace Signal", 650, 155, _font(24, True), secondary)

    title = _font(64, True)
    for index, line in enumerate(_title_lines(name, title)):
        text(line, 110, 305 + 84 * index, title, white)

    # Use the actual listed discount as the bar length. The label retains its precision.
    box(110, 643, 780, 1, 0, 0x41536A)
    text("LISTED PRICE", 110, 730, _font(25, True), secondary)
    price_text = f"${price:,.2f}"
    price_font = _font(112, True)
    while price_font.measureText(price_text) > 780:
        price_font.setSize(price_font.getSize() - 2)
    text(price_text, 102, 873, price_font, highlight)
    text(f"Listed discount   {discount:.2f}%", 110, 995, _font(36, True), white)
    box(110, 1045, 780, 24, 12, 0x324459)
    width = round(780 * max(Decimal("0"), min(Decimal("100"), discount)) / 100)
    if width:
        box(110, 1045, width, 24, 12, highlight)

    box(110, 1198, 780, 1, 0, 0x41536A)
    text("Check current price and availability", 110, 1286, _font(34, True), white)
    text("Affiliate link", 110, 1360, _font(29), secondary)
    encoded = surface.makeImageSnapshot().encodeToData(skia.kPNG, 100)
    if encoded is None:
        raise RuntimeError("Card encoding failed")
    return bytes(encoded)
