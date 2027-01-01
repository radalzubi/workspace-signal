import hashlib
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
import skia
from sqlalchemy import select

from apps.api.core.config import Settings
from apps.api.db.models import Asset
from apps.api.services.card import _font, _title_lines, render_card
from apps.api.services.demo import bootstrap_demo
from apps.api.services.media import VIDEO_FILTER, render_video


def test_unavailable_encoder_does_not_interrupt_seeding(db, tmp_path: Path, monkeypatch) -> None:
    def broken_encoder(command, **kwargs):
        Path(command[-1]).write_bytes(b"partial")
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr("apps.api.services.media.shutil.which", lambda _: "ffmpeg")
    monkeypatch.setattr("apps.api.services.media.subprocess.run", broken_encoder)
    settings = Settings(media_root=tmp_path, dry_run=True, demo_mode=True)
    result = bootstrap_demo(db, settings)
    assert result["publications"] == 4
    assert len(list(tmp_path.glob("*.png"))) == 4
    assert not list(tmp_path.glob("*.mp4"))
    assets = db.scalars(select(Asset).where(Asset.asset_type == "generated_pin")).all()
    assert len(assets) == 4
    for asset in assets:
        png = (tmp_path / Path(asset.uri).name).read_bytes()
        assert hashlib.sha256(png).hexdigest() == asset.checksum
        assert png.startswith(bytes.fromhex("89504e470d0a1a0a"))


def test_ffmpeg_preserves_top_and_bottom_of_card(tmp_path: Path) -> None:
    binary = shutil.which("ffmpeg")
    if binary is None:
        # The Python dependency bundles an executable even on hosts without a system install.
        import imageio_ffmpeg

        binary = imageio_ffmpeg.get_ffmpeg_exe()
    card = tmp_path / "card.png"
    surface = skia.Surface(1000, 1500)
    canvas = surface.getCanvas()
    canvas.clear(skia.ColorWHITE)
    for y, color in [(0, skia.ColorRED), (1460, skia.ColorBLUE)]:
        canvas.drawRect(skia.Rect.MakeXYWH(0, y, 1000, 40), skia.Paint(Color=color))
    card.write_bytes(bytes(surface.makeImageSnapshot().encodeToData(skia.kPNG, 100)))
    frame = tmp_path / "frame.png"
    subprocess.run(
        [
            binary,
            "-v",
            "error",
            "-i",
            str(card),
            "-vf",
            f"setpts=PTS+1/TB,{VIDEO_FILTER}",
            "-frames:v",
            "1",
            str(frame),
        ],
        check=True,
        timeout=20,
    )
    rgb = _pixels(frame.read_bytes())
    assert rgb.shape == (1920, 1080, 4)
    assert rgb[170, 540, 0] > 230
    assert rgb[1750, 540, 2] > 230
    assert max(rgb[10, 540, :3]) < 50


def _pixels(png: bytes):
    image = skia.Image.MakeFromEncoded(png)
    return image.toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)


def test_price_card_preserves_title_price_discount_and_disclosure() -> None:
    png = render_card("Compact desk stand", Decimal("119.05"), Decimal("25.00"), "#F97316")
    rgb = _pixels(png)
    assert rgb.shape == (1500, 1000, 4)
    assert (rgb[:, :, 3] == 255).all()
    assert (rgb[220:590, 108:890, :3] > 225).all(axis=2).sum() > 800
    assert (rgb[770:885, 100:890, 0] > 200).sum() > 800
    assert tuple(rgb[1055, 250, :3]) == (249, 115, 22)
    assert tuple(rgb[1055, 340, :3]) == (50, 68, 89)
    assert (rgb[1310:1390, 110:410, :3] > 165).all(axis=2).sum() > 250


@pytest.mark.parametrize("name", ["W" * 300, "a tall standing desk with drawers " * 9])
def test_overlong_product_titles_stay_in_their_box(name: str) -> None:
    font = _font(64, True)
    lines = _title_lines(name, font)
    assert len(lines) == 4
    assert lines[-1].endswith("…")
    assert all(0 < font.measureText(line) <= 780 for line in lines)


def test_encoder_failure_preserves_the_last_complete_video(db, tmp_path: Path, monkeypatch) -> None:
    def partial(command, **kwargs):
        Path(command[-1]).write_bytes(b"incomplete")
        raise subprocess.TimeoutExpired(command, 90)

    monkeypatch.setattr("apps.api.services.media.shutil.which", lambda _: "ffmpeg")
    monkeypatch.setattr("apps.api.services.media.subprocess.run", partial)
    original = tmp_path / "prior.mp4"
    original.write_bytes(b"original")
    variant = SimpleNamespace(media_uri="/media/prior.png", id="prior")
    with pytest.raises(subprocess.TimeoutExpired):
        render_video(db, variant, Settings(media_root=tmp_path, dry_run=True, demo_mode=True))
    assert original.read_bytes() == b"original"
    assert list(tmp_path.glob("*.mp4")) == [original]
