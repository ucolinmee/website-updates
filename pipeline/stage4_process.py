"""
Stage 4 — Image processing: compress + sequential rename.

Refactored from existing/main.py with the following fixes:
  - Threshold bug fixed: 250 * 1024 bytes (was 25000 * 1024 = ~25 MB)
  - Iterative compression: quality reduces by step each iteration until under threshold
  - Parameterized: no hardcoded paths
  - Multi-format: handles .jpg, .jpeg, .png
  - Cover slot: file named start1.* is preserved as <prefix>-000 so it sorts first

Public entry point: process_folder(folder_path, house_type, address)
"""

import os
import re
from pathlib import Path

from PIL import Image
from rich.console import Console

from pipeline.config import (
    COMPRESS_THRESHOLD_BYTES,
    COMPRESS_QUALITY_FLOOR,
    COMPRESS_QUALITY_START,
    COMPRESS_QUALITY_STEP,
)

console = Console()

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def _make_prefix(house_type: str, address: str) -> str:
    """Build the filename prefix, e.g. '5 Room Resale-412 Serangoon'."""
    address_short = address.split(",")[0].strip()
    raw = f"{house_type}-{address_short}"
    return re.sub(r'[<>:"/\\|?*]', "", raw)


def _list_images(folder: Path) -> list[Path]:
    return sorted(
        p for p in folder.iterdir()
        if p.is_file()
        and p.suffix.lower() in SUPPORTED_EXTENSIONS
        and not p.name.startswith("_")
        and p.stem != "filter_review"
    )


def _normalize_single_digit_names(folder: Path) -> None:
    """Rename bare single-digit files: 1.jpg → 01.jpg."""
    for p in list(folder.iterdir()):
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS:
            if re.fullmatch(r"\d", p.stem):
                new_name = p.parent / f"0{p.stem}{p.suffix}"
                if not new_name.exists():
                    p.rename(new_name)


def _compress_if_needed(path: Path) -> None:
    """Iteratively reduce JPEG quality until file is under the size threshold."""
    if path.stat().st_size <= COMPRESS_THRESHOLD_BYTES:
        return

    # Convert PNG to JPEG for compression
    output_path = path
    if path.suffix.lower() == ".png":
        output_path = path.with_suffix(".jpg")

    quality = COMPRESS_QUALITY_START
    with Image.open(path) as img:
        rgb = img.convert("RGB")
        while quality >= COMPRESS_QUALITY_FLOOR:
            rgb.save(output_path, "JPEG", quality=quality, optimize=True)
            if output_path.stat().st_size <= COMPRESS_THRESHOLD_BYTES:
                break
            quality -= COMPRESS_QUALITY_STEP
        else:
            console.print(f"  [yellow]Warning: {path.name} still >{COMPRESS_THRESHOLD_BYTES // 1024}KB at quality={COMPRESS_QUALITY_FLOOR}[/yellow]")

    # Remove original PNG after successful conversion
    if output_path != path and output_path.exists():
        path.unlink()


def process_folder(folder_path: str | Path, house_type: str, address: str) -> list[Path]:
    """
    Compress and sequentially rename all images in a folder.

    If a file named start1.* exists in the folder (placed by Stage 5),
    it becomes <prefix>-000 and all other images follow sequentially.

    Returns the list of final renamed file paths in order.
    """
    folder = Path(folder_path)
    prefix = _make_prefix(house_type, address)

    console.print(f"\n[bold]Processing:[/bold] {folder.name}")
    console.print(f"  Prefix: {prefix}")

    _normalize_single_digit_names(folder)

    images = _list_images(folder)
    console.print(f"  {len(images)} image(s) to process")

    # Identify the cover image (start1.*) if one was placed by Stage 5
    cover_path: Path | None = None
    for p in images:
        if p.stem.lower() == "start1":
            cover_path = p
            break

    # Compress all images first
    console.print("  Compressing...")
    for p in images:
        _compress_if_needed(p)

    # Re-list after compression (PNG→JPG conversion may have changed filenames)
    images = _list_images(folder)

    # Re-find cover after compression
    cover_path_refreshed: Path | None = None
    for p in images:
        if p.stem.lower() == "start1":
            cover_path_refreshed = p
            break

    # Build ordered sequence: cover first, then the rest in sort order
    if cover_path_refreshed:
        others = [p for p in images if p.stem.lower() != "start1"]
        ordered = [cover_path_refreshed] + others
    else:
        ordered = images

    # Rename to <prefix>-000, <prefix>-001, ... using a temp prefix to avoid conflicts
    tmp_prefix = f"__tmp_{prefix}"
    tmp_paths: list[tuple[Path, Path]] = []

    for i, p in enumerate(ordered):
        counter = f"{i:03d}"
        tmp_name = p.parent / f"{tmp_prefix}-{counter}{p.suffix.lower()}"
        p.rename(tmp_name)
        final_name = p.parent / f"{prefix}-{counter}{p.suffix.lower()}"
        tmp_paths.append((tmp_name, final_name))

    final_paths: list[Path] = []
    for tmp_path, final_path in tmp_paths:
        tmp_path.rename(final_path)
        final_paths.append(final_path)

    console.print(f"  [green]Done. {len(final_paths)} image(s) renamed.[/green]")
    return final_paths
