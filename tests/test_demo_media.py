import shutil
import subprocess
from pathlib import Path

from PIL import Image

from apps.api.core.config import Settings
from apps.api.services.demo import bootstrap_demo
from apps.api.services.media import VIDEO_FILTER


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


def test_ffmpeg_preserves_top_and_bottom_of_card(tmp_path: Path) -> None:
    binary = shutil.which("ffmpeg")
    if binary is None:
        # The Python dependency bundles an executable even on hosts without a system install.
        import imageio_ffmpeg

        binary = imageio_ffmpeg.get_ffmpeg_exe()
    card = tmp_path / "card.png"
    image = Image.new("RGB", (1000, 1500), "white")
    image.paste("red", (0, 0, 1000, 40))
    image.paste("blue", (0, 1460, 1000, 1500))
    image.save(card)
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
    with Image.open(frame) as output:
        assert output.size == (1080, 1920)
        rgb = output.convert("RGB")
        assert rgb.getpixel((540, 170))[0] > 230
        assert rgb.getpixel((540, 1750))[2] > 230
        assert max(rgb.getpixel((540, 10))) < 50
