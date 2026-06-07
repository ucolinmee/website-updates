"""
Stage 5 — Cover image selection via Claude vision.

Sends the top N images (sorted by filename) to Claude, which ranks them
by portfolio hero quality. The human picks from the ranked list.
The chosen image is renamed to start1.jpg so Stage 4 can place it as -000.

This stage runs BEFORE Stage 4 (process/rename) so the start1.jpg label
survives the sequential rename.
"""

import base64
import json
from pathlib import Path

import anthropic
from rich.console import Console

from pipeline.config import ANTHROPIC_API_KEY, ANTHROPIC_MODEL, COVER_CANDIDATE_COUNT

console = Console()

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".webp"}

COVER_SYSTEM_PROMPT = """\
You are helping select a hero/cover image for an interior design portfolio website.

The client will paste images for a single residential project. Your job is to rank
the top candidates by how well they work as a portfolio cover photo.

A great cover image:
  - Shows a wide, well-lit view of the main living space or most impressive room
  - Has strong composition with clear focal point
  - Is not cluttered with moving boxes, bags, or personal belongings
  - Avoids showing people or reflections of the photographer
  - Has no visible watermarks or overlays

Return ONLY a JSON array of the top candidates in rank order (1 = best).
Each element: { "filename": "<name>", "rank": <int>, "reason": "<one sentence>" }
Include at most 5 candidates.
"""


def _load_image_b64(path: Path) -> str:
    with open(path, "rb") as f:
        return base64.standard_b64encode(f.read()).decode("utf-8")


def _media_type(path: Path) -> str:
    ext = path.suffix.lower()
    mapping = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".heic": "image/jpeg", ".webp": "image/webp"}
    return mapping.get(ext, "image/jpeg")


def rank_cover_candidates(folder: Path) -> list[dict]:
    """
    Send top COVER_CANDIDATE_COUNT images to Claude for ranking.
    Returns list of {filename, rank, reason} dicts, sorted by rank.
    """
    images = sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
        and not p.name.startswith("_")
        and p.stem.lower() != "start1"
    )

    candidates = images[:COVER_CANDIDATE_COUNT]
    if not candidates:
        raise ValueError(f"No images found in {folder}")

    console.print(f"\n[bold]Cover selection:[/bold] sending {len(candidates)} image(s) to Claude...")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    content = []
    for p in candidates:
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": _media_type(p),
                "data": _load_image_b64(p),
            },
        })
        content.append({"type": "text", "text": f"Filename: {p.name}"})

    content.append({
        "type": "text",
        "text": f"Rank the top cover image candidates from the {len(candidates)} images above.",
    })

    response = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=1024,
        system=COVER_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": content}],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    results: list[dict] = json.loads(raw)
    return sorted(results, key=lambda x: x.get("rank", 999))


def set_cover_image(folder: Path, chosen_filename: str) -> Path:
    """Rename the chosen file to start1.jpg so Stage 4 places it as -000."""
    src = folder / chosen_filename
    if not src.exists():
        raise FileNotFoundError(f"Chosen cover image not found: {src}")

    dest = folder / "start1.jpg"
    if dest.exists() and dest != src:
        dest.unlink()

    src.rename(dest)
    console.print(f"  Renamed {chosen_filename} → start1.jpg")
    return dest
