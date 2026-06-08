"""
Stage 2 — Google Drive download.

Downloads all images from a Drive folder URL into:
    data/<batch_label>/<house_type> - <address>/

Re-runs are safe: already-downloaded files are skipped.
"""

import os
import re
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

from pipeline.config import (
    DRIVE_EDITED_SUBFOLDER,
    GOOGLE_CREDENTIALS_JSON,
    GOOGLE_TOKEN_JSON,
    GOOGLE_SCOPES,
)
from pipeline.stage1_ingest import Job

console = Console()

IMAGE_MIME_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/heic",
    "image/heif",
    "image/webp",
}


def _get_drive_service():
    creds = None
    if os.path.exists(GOOGLE_TOKEN_JSON):
        creds = Credentials.from_authorized_user_file(GOOGLE_TOKEN_JSON, GOOGLE_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(GOOGLE_CREDENTIALS_JSON, GOOGLE_SCOPES)
            creds = flow.run_local_server(port=0, open_browser=False)
        with open(GOOGLE_TOKEN_JSON, "w") as token:
            token.write(creds.to_json())

    return build("drive", "v3", credentials=creds)


def _extract_folder_id(url: str) -> str:
    """Parse a Google Drive folder URL and return the folder ID."""
    patterns = [
        r"/folders/([a-zA-Z0-9_-]+)",
        r"[?&]id=([a-zA-Z0-9_-]+)",
        r"^([a-zA-Z0-9_-]{25,})$",  # bare ID
    ]
    for pattern in patterns:
        m = re.search(pattern, url)
        if m:
            return m.group(1)
    raise ValueError(f"Cannot parse folder ID from URL: {url!r}")


def _list_images_in_folder(service, folder_id: str) -> list[dict]:
    """Recursively list all image files under a Drive folder."""
    results = []
    page_token = None

    while True:
        query = f"'{folder_id}' in parents and trashed = false"
        resp = (
            service.files()
            .list(
                q=query,
                fields="nextPageToken, files(id, name, mimeType, size)",
                pageToken=page_token,
                pageSize=1000,
            )
            .execute()
        )

        for f in resp.get("files", []):
            if f["mimeType"] == "application/vnd.google-apps.folder":
                results.extend(_list_images_in_folder(service, f["id"]))
            elif f["mimeType"] in IMAGE_MIME_TYPES:
                results.append(f)

        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    return results


def _download_file(service, file_id: str, dest_path: Path) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    request = service.files().get_media(fileId=file_id)
    with open(dest_path, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()


def _find_subfolder(service, parent_folder_id: str, name: str) -> str | None:
    """Return the Drive folder ID of an immediate child matching `name` (case-insensitive)."""
    resp = (
        service.files()
        .list(
            q=(
                f"'{parent_folder_id}' in parents"
                " and mimeType='application/vnd.google-apps.folder'"
                " and trashed=false"
            ),
            fields="files(id, name)",
            pageSize=50,
        )
        .execute()
    )
    for f in resp.get("files", []):
        if f["name"].lower() == name.lower():
            return f["id"]
    return None


def download_from_spec(spec: dict, dest_parent: Path) -> list[Path]:
    """
    Download images from the 'Edited with Logo' subfolder of a shared Drive folder.

    spec:        one item from the downloads array {name, type, link}
    dest_parent: resolved local parent directory (the 'parent' field from the JSON)

    Returns list of newly downloaded file Paths (already-present files are skipped).
    """
    service = _get_drive_service()

    folder_id = _extract_folder_id(spec["link"])

    target_id = _find_subfolder(service, folder_id, DRIVE_EDITED_SUBFOLDER)
    if not target_id:
        raise FileNotFoundError(
            f"No subfolder named '{DRIVE_EDITED_SUBFOLDER}' found in the Drive folder for "
            f"'{spec['name']}'. Check the link or the folder contents."
        )

    images = _list_images_in_folder(service, target_id)
    if not images:
        raise FileNotFoundError(
            f"No images found in '{DRIVE_EDITED_SUBFOLDER}' for '{spec['name']}'."
        )

    dest_dir = dest_parent / spec["name"]
    dest_dir.mkdir(parents=True, exist_ok=True)

    console.print(f"\n[bold]Downloading:[/bold] {spec['name']}")
    console.print(f"  Drive source : {spec['link']}")
    console.print(f"  Subfolder    : {DRIVE_EDITED_SUBFOLDER}")
    console.print(f"  Destination  : {dest_dir}")
    console.print(f"  Images found : {len(images)}")

    downloaded: list[Path] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task(f"Downloading {len(images)} image(s)...", total=len(images))
        skipped = 0

        for img in images:
            dest_file = dest_dir / img["name"]
            if dest_file.exists():
                skipped += 1
                progress.advance(task)
                continue
            _download_file(service, img["id"], dest_file)
            downloaded.append(dest_file)
            progress.advance(task)

    console.print(
        f"  [green]Done. {len(downloaded)} downloaded[/green]"
        + (f"  [dim]{skipped} skipped (already present)[/dim]" if skipped else "")
    )
    return downloaded


def fetch_job(job: Job, batch_label: str, data_root: str = "data") -> Path:
    """
    Download all images for a single job from Google Drive.
    Returns the local folder path where images were saved.
    """
    if not job.get("drive_link"):
        raise ValueError(f"Job has no drive_link: {job}")

    safe_house_type = re.sub(r'[<>:"/\\|?*]', "", job["house_type"])
    safe_address = re.sub(r'[<>:"/\\|?*]', "", job["address"])
    folder_name = f"{safe_house_type} - {safe_address}"
    local_folder = Path(data_root) / batch_label / folder_name
    local_folder.mkdir(parents=True, exist_ok=True)

    console.print(f"\n[bold]Fetching:[/bold] {folder_name}")

    service = _get_drive_service()
    folder_id = _extract_folder_id(job["drive_link"])
    files = _list_images_in_folder(service, folder_id)

    console.print(f"  Found {len(files)} image(s) in Drive folder")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Downloading...", total=len(files))
        downloaded = 0
        skipped = 0

        for f in files:
            dest = local_folder / f["name"]
            if dest.exists():
                skipped += 1
                progress.advance(task)
                continue
            _download_file(service, f["id"], dest)
            downloaded += 1
            progress.advance(task)

    console.print(f"  [green]Downloaded: {downloaded}[/green]  [dim]Skipped (already present): {skipped}[/dim]")
    return local_folder


def fetch_all_jobs(jobs: list[Job], batch_label: str, data_root: str = "data") -> dict[str, Path]:
    """
    Download images for all new_project jobs that have a drive_link.
    Returns mapping of job address → local folder path.
    """
    result: dict[str, Path] = {}
    for job in jobs:
        if job.get("type") != "new_project" or not job.get("drive_link"):
            console.print(f"[dim]Skipping non-project or linkless job: {job.get('house_type', '')} {job.get('address', '')}[/dim]")
            continue
        local_folder = fetch_job(job, batch_label, data_root)
        result[job["address"]] = local_folder
    return result
