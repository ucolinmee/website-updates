"""
Stage 3 — Image filtering: perceptual dedup + owner/non-interior detection.

Two-pass approach:
  1. imagehash perceptual dedup (deterministic, no LLM)
  2. Claude vision for owner photos, outdoor-only, utility areas

Flagged images are never deleted — they move to a _flagged/ subfolder.
A filter_review.json sidecar is written with the final keep/flag decisions.
"""

import base64
import json
import os
import shutil
from pathlib import Path

import imagehash
from PIL import Image
import anthropic
from rich.console import Console

from pipeline.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    DEDUP_HASH_THRESHOLD,
    FILTER_BATCH_SIZE,
)

console = Console()

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".webp"}

VISION_SYSTEM_PROMPT = """\
You are reviewing interior design portfolio photos on behalf of an interior design firm.
Flag any image that should NOT appear in a client portfolio for any of these reasons:
  - Contains people or visible faces
  - Is an outdoor-only shot with no interior visible
  - Shows utility areas: meter boxes, external corridors, void decks, bin centres
  - Is blurry, heavily overexposed, or otherwise low quality

Return ONLY a JSON array. Each element:
  { "filename": "<name>", "flag": true|false, "reason": "<short reason or empty string>" }

Order must match the order of images provided.
"""


def _load_images(folder: Path) -> list[Path]:
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS and p.name != "filter_review.json"
    )


def _perceptual_dedup(image_paths: list[Path]) -> list[dict]:
    """Return list of flagged items for duplicates (smaller file of each pair)."""
    hashes: list[tuple[imagehash.ImageHash, Path]] = []
    for p in image_paths:
        try:
            with Image.open(p) as img:
                h = imagehash.average_hash(img)
            hashes.append((h, p))
        except Exception as e:
            console.print(f"  [yellow]Warning: could not hash {p.name}: {e}[/yellow]")

    flagged: list[dict] = []
    seen_as_dup: set[str] = set()

    for i, (h1, p1) in enumerate(hashes):
        if p1.name in seen_as_dup:
            continue
        for j, (h2, p2) in enumerate(hashes):
            if i >= j or p2.name in seen_as_dup:
                continue
            if abs(h1 - h2) <= DEDUP_HASH_THRESHOLD:
                # Keep the larger file, flag the smaller
                smaller = p1 if p1.stat().st_size <= p2.stat().st_size else p2
                seen_as_dup.add(smaller.name)
                larger = p2 if smaller == p1 else p1
                flagged.append({
                    "filename": smaller.name,
                    "flag": True,
                    "reason": f"Duplicate of {larger.name} (perceptual hash)",
                })

    return flagged


def _image_to_base64(path: Path) -> str:
    with open(path, "rb") as f:
        return base64.standard_b64encode(f.read()).decode("utf-8")


def _media_type(path: Path) -> str:
    ext = path.suffix.lower()
    mapping = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".heic": "image/jpeg", ".webp": "image/webp"}
    return mapping.get(ext, "image/jpeg")


def _vision_filter_batch(paths: list[Path]) -> list[dict]:
    """Send a batch of images to Claude vision and return flag decisions."""
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    image_content = []
    for p in paths:
        image_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": _media_type(p),
                "data": _image_to_base64(p),
            },
        })
        image_content.append({"type": "text", "text": f"Filename: {p.name}"})

    image_content.append({
        "type": "text",
        "text": f"Review the {len(paths)} images above and return your JSON array.",
    })

    response = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=1024,
        system=VISION_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": image_content}],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    return json.loads(raw)


def _vision_filter_all(keep_paths: list[Path]) -> list[dict]:
    """Run vision filter in batches, return combined results."""
    all_results: list[dict] = []
    for i in range(0, len(keep_paths), FILTER_BATCH_SIZE):
        batch = keep_paths[i:i + FILTER_BATCH_SIZE]
        console.print(f"  Vision filter: batch {i // FILTER_BATCH_SIZE + 1} ({len(batch)} images)...")
        results = _vision_filter_batch(batch)
        all_results.extend(results)
    return all_results


def filter_folder(folder: Path) -> tuple[list[str], list[dict]]:
    """
    Run both dedup and vision filtering on a folder.
    Returns (keep_filenames, flagged_items).
    Does NOT move any files — caller (main.py via HITL) does that.
    """
    console.print(f"\n[bold]Filtering:[/bold] {folder.name}")
    images = _load_images(folder)
    console.print(f"  {len(images)} image(s) found")

    # Pass 1: perceptual dedup
    console.print("  Pass 1: perceptual dedup...")
    dup_flagged = _perceptual_dedup(images)
    dup_filenames = {d["filename"] for d in dup_flagged}
    console.print(f"  {len(dup_flagged)} duplicate(s) flagged")

    # Pass 2: vision filter on non-dup images
    remaining = [p for p in images if p.name not in dup_filenames]
    console.print(f"  Pass 2: vision filter on {len(remaining)} image(s)...")
    vision_results = _vision_filter_all(remaining) if remaining else []
    vision_flagged = [r for r in vision_results if r.get("flag")]
    console.print(f"  {len(vision_flagged)} image(s) flagged by vision filter")

    all_flagged = dup_flagged + vision_flagged
    flagged_filenames = {f["filename"] for f in all_flagged}
    keep_filenames = [p.name for p in images if p.name not in flagged_filenames]

    # Write sidecar
    sidecar = {"keep": keep_filenames, "flagged": all_flagged}
    sidecar_path = folder / "filter_review.json"
    with open(sidecar_path, "w", encoding="utf-8") as f:
        json.dump(sidecar, f, indent=2, ensure_ascii=False)
    console.print(f"  Sidecar written: {sidecar_path.name}")

    return keep_filenames, all_flagged


def apply_filter_decisions(folder: Path, to_move: list[dict]) -> None:
    """Move approved flagged images to _flagged/ subfolder."""
    if not to_move:
        return
    flagged_dir = folder / "_flagged"
    flagged_dir.mkdir(exist_ok=True)
    for item in to_move:
        src = folder / item["filename"]
        if src.exists():
            shutil.move(str(src), str(flagged_dir / item["filename"]))
            console.print(f"  Moved to _flagged/: {item['filename']}")
