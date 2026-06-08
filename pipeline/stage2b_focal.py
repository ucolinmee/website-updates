"""
Stage 2b — Focal Collective (Pixieset) download via Playwright headless browser.

Automates the gallery download form, selects the Watermark / High-Resolution
options, downloads the ZIP, and extracts images flat to the destination folder.

If selectors break after a Pixieset UI update, update the constants at the top
of this file. To debug visually, temporarily set headless=False in download_from_focal.
"""

import shutil
import tempfile
import zipfile
from pathlib import Path

from rich.console import Console

from pipeline.config import FOCAL_DOWNLOAD_EMAIL

console = Console()

# ── Selector constants — update here if Pixieset changes their UI ─────────────
_DOWNLOAD_BTN_TEXT   = "Download"                 # main download button on the gallery page
_EMAIL_FIELD         = '#DownloadLoginForm_email'
_PIN_FIELD           = '#DownloadLoginForm_download_pin'
_SUBMIT_BTN_SEL      = "#collection-download-btn" # submit button on the email+PIN form
_WATERMARK_OPTION    = "Watermark Version"        # version option to select
_HIRES_OPTION        = "High Resolution"          # size option to select
_START_DOWNLOAD_TEXT    = "START DOWNLOAD"        # final trigger button
_DOWNLOAD_EXISTING_TEXT = "DOWNLOAD EXISTING"     # prompt shown if a prior ZIP exists

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}

# 2-minute timeout for the ZIP download — high-res files can be large
_DOWNLOAD_TIMEOUT_MS = 120_000


def _extract_zip_images(zip_path: Path, dest_dir: Path) -> list[Path]:
    """Extract image files from a ZIP flat into dest_dir (ignores subdirectory structure)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            if Path(name).suffix.lower() in IMAGE_EXTENSIONS:
                filename = Path(name).name
                dest_file = dest_dir / filename
                if dest_file.exists():
                    continue
                with zf.open(name) as src, open(dest_file, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                extracted.append(dest_file)
    return extracted


def download_from_focal(spec: dict, dest_parent: Path) -> list[Path]:
    """
    Download images from a Focal Collective (Pixieset) gallery.

    spec:        download item dict {name, type, link, pin}
    dest_parent: resolved local parent directory

    Returns list of newly extracted image Paths.
    """
    from playwright.sync_api import sync_playwright  # lazy import — not needed for g-drive

    if not FOCAL_DOWNLOAD_EMAIL:
        raise RuntimeError(
            "FOCAL_DOWNLOAD_EMAIL is not set in .env — "
            "add it with any valid email address (used for Pixieset download tracking)."
        )

    pin = spec.get("pin")
    if pin is None:
        raise ValueError(f"'pin' is required for focal downloads (project: {spec['name']!r})")

    dest_dir = dest_parent / spec["name"]

    console.print(f"\n[bold]Downloading (Focal):[/bold] {spec['name']}")
    console.print(f"  Gallery URL  : {spec['link']}")
    console.print(f"  Destination  : {dest_dir}")

    tmp_path: Path | None = None

    from playwright_stealth import Stealth
    with Stealth().use_sync(sync_playwright()) as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()

        console.print("  [dim]Opening gallery page...[/dim]")
        page.goto(spec["link"], wait_until="load", timeout=30_000)

        # 1. Navigate to the download auth page via the button's href (element may be hidden)
        dl_btn = page.locator("a.download-btn")
        if dl_btn.count() > 0:
            href = dl_btn.first.get_attribute("href")
            if href:
                from urllib.parse import urlparse
                parsed = urlparse(spec["link"])
                base = f"{parsed.scheme}://{parsed.netloc}"
                auth_url = href if href.startswith("http") else base + href
                console.print(f"  [dim]Navigating to download auth page...[/dim]")
                page.goto(auth_url, wait_until="load", timeout=30_000)
            else:
                page.evaluate("document.querySelector('a.download-btn').click()")
        else:
            page.get_by_text(_DOWNLOAD_BTN_TEXT, exact=False).first.click(force=True)

        # 2. Fill in email + PIN and submit
        page.wait_for_selector(_EMAIL_FIELD, timeout=15_000)
        page.fill(_EMAIL_FIELD, FOCAL_DOWNLOAD_EMAIL)
        page.fill(_PIN_FIELD, str(pin))
        console.print("  [dim]Submitting credentials...[/dim]")
        page.locator(_SUBMIT_BTN_SEL).click()
        page.wait_for_load_state("load")
        # 3. After credentials, Pixieset may offer a previously-prepared ZIP.
        #    Check for the prompt; if present, reuse existing ZIP, otherwise go through
        #    the normal Watermark / High-Resolution selection flow.
        existing_btn = page.get_by_text(_DOWNLOAD_EXISTING_TEXT, exact=False)
        try:
            existing_btn.wait_for(state="visible", timeout=5_000)
            console.print("  [dim]Existing download found — reusing it.[/dim]")
            existing_btn.click()
        except Exception:
            # No existing-download prompt — normal selection flow
            page.wait_for_selector(f"text={_WATERMARK_OPTION}", timeout=30_000)
            page.get_by_text(_WATERMARK_OPTION, exact=False).first.click()

            page.wait_for_selector(f"text={_HIRES_OPTION}", timeout=15_000)
            page.get_by_text(_HIRES_OPTION, exact=False).first.click()

            console.print("  [dim]Starting download (server is preparing ZIP)...[/dim]")
            page.get_by_text(_START_DOWNLOAD_TEXT, exact=False).first.click()

        # Wait for the download link to appear (up to _DOWNLOAD_TIMEOUT_MS while server zips)
        page.wait_for_selector("a.download-link", timeout=_DOWNLOAD_TIMEOUT_MS)

        # Click the link and capture the file
        with page.expect_download(timeout=300_000) as dl_info:
            page.locator("a.download-link").first.click()

        download_obj = dl_info.value
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        download_obj.save_as(tmp_path)

        browser.close()

    size_kb = tmp_path.stat().st_size // 1024
    console.print(f"  ZIP received ({size_kb} KB) — extracting images...")
    extracted = _extract_zip_images(tmp_path, dest_dir)
    tmp_path.unlink(missing_ok=True)

    console.print(f"  [green]Done. {len(extracted)} image(s) extracted.[/green]")
    return extracted
