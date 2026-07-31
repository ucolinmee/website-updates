"""
Stage 3 — Wix Media Manager folder-based upload.

Flow per project:
  1. Find or create quarter folder in Media Manager root (e.g. "NEW Q2 2026")
  2. Find or create project subfolder inside it (e.g. "5 Room Resale - 123 Abc Street")
  3. For each image: generate upload URL → PUT binary → record result

Confirmed working API shapes (from smoke testing):
  - Folder listing:  GET  /site-media/v1/folders?parentFolderId={id}
  - Folder create:   POST /site-media/v1/folders  {"parentFolderId": "...", "displayName": "..."}
  - Upload URL:      POST /site-media/v1/files/generate-upload-url  {fileName, mimeType, parentFolderId}
  - Upload binary:   PUT <uploadUrl>  → response {"file": {id, url, parentFolderId, ...}}
"""

import time
from pathlib import Path
from urllib.parse import quote

import requests
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn

from pipeline.config import (
    COLLECTION_GALLERY_FIELD,
    COLLECTION_TITLE_FIELD,
    COLLECTION_NAME_FIELD,
    UPLOAD_RATE_LIMIT_SLEEP,
    WIX_API_KEY,
    WIX_DATA_ITEMS_ENDPOINT,
    WIX_FOLDERS_ENDPOINT,
    WIX_SITE_ID,
    WIX_UPLOAD_URL_ENDPOINT,
)

console = Console()

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".webp"}
MEDIA_ROOT = "media-root"


def _site_headers() -> dict:
    return {
        "Authorization": WIX_API_KEY,
        "wix-site-id": WIX_SITE_ID,
        "Content-Type": "application/json",
    }


# ── Folder helpers ────────────────────────────────────────────────────────────

def _list_folders(parent_folder_id: str) -> list[dict]:
    r = requests.get(
        WIX_FOLDERS_ENDPOINT,
        headers=_site_headers(),
        params={"parentFolderId": parent_folder_id},
        timeout=15,
    )
    r.raise_for_status()
    return r.json().get("folders", [])


def _find_folder(display_name: str, parent_folder_id: str) -> str | None:
    """Return the folder ID if a folder with this display name exists in the parent."""
    folders = _list_folders(parent_folder_id)
    for f in folders:
        if (f.get("displayName") or "").lower() == display_name.lower():
            return f.get("id") or f.get("folderId") or f.get("_id")
    return None


def _create_folder(display_name: str, parent_folder_id: str) -> str:
    """Create a folder and return its ID. Raises on failure."""
    r = requests.post(
        WIX_FOLDERS_ENDPOINT,
        headers=_site_headers(),
        json={"parentFolderId": parent_folder_id, "displayName": display_name},
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    folder = data.get("folder") or data
    folder_id = folder.get("id") or folder.get("folderId") or folder.get("_id")
    if not folder_id:
        raise ValueError(f"Could not extract folder ID from response: {data}")
    return folder_id


def _find_or_create_folder(display_name: str, parent_folder_id: str) -> str:
    """Return ID of existing folder or create one."""
    existing = _find_folder(display_name, parent_folder_id)
    if existing:
        console.print(f"  Found existing folder: [cyan]{display_name}[/cyan] ({existing})")
        return existing
    folder_id = _create_folder(display_name, parent_folder_id)
    console.print(f"  Created folder: [green]{display_name}[/green] ({folder_id})")
    return folder_id


# ── File upload helpers ───────────────────────────────────────────────────────

def _mime_type(path: Path) -> str:
    ext = path.suffix.lower()
    return "image/png" if ext == ".png" else "image/jpeg"


def _generate_upload_url(file_name: str, mime_type: str, parent_folder_id: str) -> str:
    r = requests.post(
        WIX_UPLOAD_URL_ENDPOINT,
        headers=_site_headers(),
        json={"fileName": file_name, "mimeType": mime_type, "parentFolderId": parent_folder_id},
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    url = data.get("uploadUrl") or data.get("upload_url")
    if not url:
        raise ValueError(f"No uploadUrl in response: {data}")
    return url


def _put_image(upload_url: str, image_path: Path) -> dict:
    """PUT image binary to upload URL. Returns the file dict from the response."""
    mime = _mime_type(image_path)
    with open(image_path, "rb") as f:
        r = requests.put(upload_url, data=f, headers={"Content-Type": mime}, timeout=60)
    r.raise_for_status()
    data = r.json()
    return data.get("file") or data.get("fileInfo") or data


# ── Public entry point ────────────────────────────────────────────────────────

def upload_project(
    local_folder: Path,
    quarter_name: str,
    project_name: str,
) -> list[dict]:
    """
    Upload all images from local_folder to Wix Media Manager.

    Creates folder structure:  <quarter_name> / <project_name> / <images>

    Returns list of {filename, file_id, url, parent_folder_id} for each uploaded image.
    """
    if not WIX_API_KEY or not WIX_SITE_ID:
        raise RuntimeError("WIX_API_KEY and JESIGNS_SITE_ID must be set in .env")

    images = sorted(
        p for p in local_folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS and not p.name.startswith("_")
    )
    if not images:
        raise ValueError(f"No images found in {local_folder}")

    console.print(f"\n[bold]Uploading:[/bold] {project_name}")
    console.print(f"  Quarter folder : {quarter_name}")
    console.print(f"  Local source   : {local_folder}")
    console.print(f"  Images         : {len(images)}")

    quarter_id = _find_or_create_folder(quarter_name, MEDIA_ROOT)

    existing_project_id = _find_folder(project_name, quarter_id)
    if existing_project_id:
        console.print(f"  [yellow]Skipping — project folder already exists ({existing_project_id})[/yellow]")
        return []

    project_id = _create_folder(project_name, quarter_id)
    console.print(f"  Created folder: [green]{project_name}[/green] ({project_id})")

    results: list[dict] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task(f"Uploading {len(images)} image(s)...", total=len(images))

        for img_path in images:
            mime = _mime_type(img_path)
            upload_url = _generate_upload_url(img_path.name, mime, project_id)
            file_info = _put_image(upload_url, img_path)

            media_img = (file_info.get("media") or {}).get("image", {}).get("image", {})
            results.append({
                "filename": img_path.name,
                "file_id": file_info.get("id"),
                "url": file_info.get("url"),
                "parent_folder_id": file_info.get("parentFolderId"),
                "width": media_img.get("width"),
                "height": media_img.get("height"),
            })

            progress.advance(task)
            time.sleep(UPLOAD_RATE_LIMIT_SLEEP)

    console.print(f"  [green]Done. {len(results)} image(s) uploaded to '{project_name}'[/green]")
    return results


# ── Collection insert ─────────────────────────────────────────────────────────

def _build_gallery_items(file_results: list[dict], title: str = "", description: str = "") -> list[dict]:
    """Build gallery items in wix:image:// format with dimensions for MEDIA_GALLERY fields."""
    items = []
    for r in sorted(file_results, key=lambda x: x["filename"]):
        file_id = r.get("file_id", "")
        filename = r.get("filename", "")
        width = r.get("width")
        height = r.get("height")
        if file_id:
            encoded = quote(filename, safe=".-_~")
            src = f"wix:image://v1/{file_id}/{encoded}"
            if width and height:
                src += f"#originWidth={width}&originHeight={height}"
            items.append({
                "type": "image",
                "src": src,
                "title": title,
                "description": description,
            })
    return items


def _find_collection_item(collection_id: str, title: str) -> str | None:
    r = requests.post(
        WIX_DATA_ITEMS_ENDPOINT + "/query",
        headers=_site_headers(),
        json={
            "dataCollectionId": collection_id,
            "query": {"filter": {COLLECTION_TITLE_FIELD: {"$eq": title}}},
        },
        timeout=15,
    )
    if r.status_code != 200:
        return None
    items = r.json().get("dataItems", [])
    return items[0].get("id") if items else None


def insert_collection_item(
    collection_id: str,
    project_name: str,
    file_results: list[dict],
) -> dict:
    """
    Insert one item into a Wix Data Collection for this project.
    Skips if an item with the same title already exists (idempotent).
    Returns the inserted dataItem dict, or {} if skipped.
    """
    parts = project_name.split(" - ", maxsplit=1)
    img_title       = parts[0].strip()
    img_description = parts[1].strip() if len(parts) > 1 else ""

    existing = _find_collection_item(collection_id, project_name)
    if existing:
        console.print(f"  [yellow]Collection item already exists — skipping ({existing})[/yellow]")
        return {}

    gallery = _build_gallery_items(file_results, title=img_title, description=img_description)

    r = requests.post(
        WIX_DATA_ITEMS_ENDPOINT,
        headers=_site_headers(),
        json={
            "dataCollectionId": collection_id,
            "dataItem": {
                "data": {
                    COLLECTION_TITLE_FIELD:   project_name,
                    COLLECTION_GALLERY_FIELD: gallery,
                    COLLECTION_NAME_FIELD: project_name,
                }
            },
        },
        timeout=15,
    )
    if not r.ok:
        try:
            console.print(f"  [red]Insert error body: {r.json()}[/red]")
        except Exception:
            console.print(f"  [red]Insert error body: {r.text[:500]}[/red]")
    r.raise_for_status()
    item = r.json().get("dataItem") or r.json()
    console.print(f"  [green]Collection item created: {item.get('id')}[/green]")
    return item
