from __future__ import annotations

import hashlib
import shutil
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy.orm import Session

from apps.api.core.config import Settings
from apps.api.db.models import Asset, ContentVariant
from apps.api.services.card import render_card
from apps.api.services.content import load_templates


class StorageProvider(ABC):
    @abstractmethod
    def public_uri(self, path: Path) -> str:
        raise NotImplementedError


class LocalStorageProvider(StorageProvider):
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def public_uri(self, path: Path) -> str:
        resolved = path.resolve()
        if self.root not in resolved.parents:
            raise ValueError("Media path escaped configured storage root")
        return f"/media/{resolved.relative_to(self.root)}"


@contextmanager
def _staged_file(destination: Path) -> Iterator[Path]:
    """A failed retry must leave the last complete asset intact."""
    with NamedTemporaryFile(dir=destination.parent, suffix=destination.suffix, delete=False) as handle:
        staging = Path(handle.name)
    try:
        yield staging
        if not staging.stat().st_size:
            raise OSError("Renderer produced an empty file")
        staging.replace(destination)
    finally:
        staging.unlink(missing_ok=True)


def render_pin(db: Session, variant: ContentVariant, settings: Settings) -> str:
    storage = LocalStorageProvider(settings.media_root)
    product = variant.idea.deal.product
    templates = load_templates()
    accent = templates.get(variant.template_key, templates["deal_alert"])["accent"]
    png = render_card(product.product_name, product.current_price, product.discount_percent, accent)
    output = storage.root / f"{variant.id}.png"
    with _staged_file(output) as staging:
        staging.write_bytes(png)
    checksum = hashlib.sha256(png).hexdigest()
    db.add(
        Asset(
            product_id=product.id,
            asset_type="generated_pin",
            uri=storage.public_uri(output),
            source="DealForge original template renderer",
            license="Original generated composition",
            authorization="Generated from supplied product facts; no third-party media embedded",
            checksum=checksum,
        )
    )
    variant.media_uri = storage.public_uri(output)
    db.commit()
    return variant.media_uri


# Fit the complete price card into a vertical video, including the disclosure.
# Cropping a 1080x1620 image to a taller 1080x1920 frame fails in FFmpeg.
VIDEO_FILTER = (
    "scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,"
    "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x08111F,setsar=1,"
    "fade=t=in:st=0:d=0.4,fade=t=out:st=24.3:d=0.7"
)


def render_video(db: Session, variant: ContentVariant, settings: Settings) -> str | None:
    if not variant.media_uri:
        render_pin(db, variant, settings)
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return None
    root = settings.media_root.resolve()
    image_path = root / Path(variant.media_uri or "").name
    output = root / f"{variant.id}.mp4"
    command = [
        ffmpeg,
        "-y",
        "-loop",
        "1",
        "-i",
        str(image_path),
        "-vf",
        VIDEO_FILTER,
        "-t",
        "25",
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
    ]
    with _staged_file(output) as staging:
        subprocess.run([*command, str(staging)], check=True, timeout=90, capture_output=True)  # noqa: S603
    return LocalStorageProvider(settings.media_root).public_uri(output)
