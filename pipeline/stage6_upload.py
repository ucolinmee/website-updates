"""
Stage 6 — Wix upload: Media Manager + Data Collections.

Per image:
  1. POST /site-media/v1/files/upload/url  → get upload URL
  2. PUT <upload_url> with image binary     → get wixMediaUrl
  3. POST /wix-data/v2/items               → insert collection item

Headers: Authorization: <api_key> (no Bearer prefix), wix-site-id: <id>
"""

import time
from pathlib import Path

import requests
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

from pipeline.config import (
    WIX_API_KEY,
    WIX_SITE_ID,
    COLLECTION_IDS,
    UPLOAD_RATE_LIMIT_SLEEP,
    WIX_UPLOAD_URL_ENDPOINT,
    WIX_DATA_ITEMS_ENDPOINT,
)

console = Console()

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def _site_headers() -> dict:
    return {
        "Authorization": WIX_API_KEY,
        "wix-site-id": WIX_SITE_ID,
        "Content-Type": "application/json",
    }


def _get_upload_url(file_name: str, mime_type: str) -> str:
    r = requests.post(
        WIX_UPLOAD_URL_ENDPOINT,
        headers=_site_headers(),
        json={"fileName": file_name, "mimeType": mime_type},
    )
    r.raise_for_status()
    data = r.json()
    url = data.get("uploadUrl") or data.get("upload_url")
    if not url:
        raise ValueError(f"No uploadUrl in response: {data}")
    return url


def _upload_binary(upload_url: str, image_path: Path) -> str:
    """PUT image to upload URL, return the wixMediaUrl."""
    ext = image_path.suffix.lower()
    mime = "image/png" if ext == ".png" else "image/jpeg"

    with open(image_path, "rb") as f:
        r = requests.put(upload_url, data=f, headers={"Content-Type": mime})
    r.raise_for_status()

    data = r.json()
    # Response shape varies — try common paths
    url = (
        data.get("file", {}).get("url")
        or data.get("fileInfo", {}).get("url")
        or data.get("url")
    )
    if not url:
        raise ValueError(f"No media URL in upload response: {data}")
    return url


def _insert_collection_item(
    collection_id: str,
    house_type: str,
    address: str,
    wix_media_url: str,
    file_name: str,
) -> str:
    """Insert one item into a Wix Data Collection. Returns the new item ID."""
    r = requests.post(
        WIX_DATA_ITEMS_ENDPOINT,
        headers=_site_headers(),
        json={
            "collectionId": collection_id,
            "dataItem": {
                "data": {
                    "title": house_type,
                    "description": address,
                    "image": wix_media_url,
                    "fileName": file_name,
                }
            },
        },
    )
    r.raise_for_status()
    return r.json().get("dataItem", {}).get("id", "")


def upload_folder(
    folder: Path,
    house_type: str,
    address: str,
) -> list[dict]:
    """
    Upload all images in folder to Wix.
    Returns list of {filename, wix_media_url, item_id} for each uploaded image.
    """
    if not WIX_API_KEY or not WIX_SITE_ID:
        raise RuntimeError("WIX_API_KEY and WIX_SITE_ID must be set in .env")

    collection_id = COLLECTION_IDS.get(house_type)
    if not collection_id:
        raise ValueError(
            f"No collection ID configured for house type '{house_type}'. "
            f"Add it to COLLECTION_IDS in pipeline/config.py after running smoke_test_wix.py."
        )

    images = sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS and not p.name.startswith("_")
    )

    if not images:
        raise ValueError(f"No images found in {folder}")

    results: list[dict] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task(f"Uploading {len(images)} images...", total=len(images))

        for img_path in images:
            ext = img_path.suffix.lower()
            mime = "image/png" if ext == ".png" else "image/jpeg"

            upload_url = _get_upload_url(img_path.name, mime)
            wix_url = _upload_binary(upload_url, img_path)
            item_id = _insert_collection_item(collection_id, house_type, address, wix_url, img_path.name)

            results.append({
                "filename": img_path.name,
                "wix_media_url": wix_url,
                "item_id": item_id,
            })

            progress.advance(task)
            time.sleep(UPLOAD_RATE_LIMIT_SLEEP)

    console.print(f"  [green]Uploaded {len(results)} image(s) to collection '{house_type}'[/green]")
    return results
