"""
Wix Portfolio Automation — process images and upload to Wix.

Usage:
    python main.py --input batch.json
    python main.py --input batch.json --dry-run   # preview without writing to Wix

Input JSON format (same file used by download.py):
    {
      "parent":     "C:/Users/Colin/Downloads/Q2'26 Updates",
      "wix-parent": "Q2 2026",
      "downloads": [
        {
          "name":       "5 Room Resale - 123 Abc Street",
          "house-type": "5 Room Resale",
          "type":       "focal",
          "link":       "https://focalcollective.pixieset.com/...",
          "pin":        1234
        }
      ]
    }

Steps performed:
    1. Compress oversized images and sequentially rename them
    2. Show upload preview and ask for confirmation
    3. Upload images to Wix Media Manager and insert collection items
"""

import argparse
import json
import sys
from pathlib import Path

import questionary
from rich.console import Console
from rich.table import Table

from pipeline import stage2_process, stage3_upload
from pipeline.config import get_collection_id
from pipeline.utils import resolve_path

console = Console()


def load_batch(input_path: str) -> tuple[Path, str, list[dict]]:
    path = Path(input_path)
    if not path.exists():
        console.print(f"[bold red]Input file not found: {input_path}[/bold red]")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    raw_parent = data.get("parent", "").strip()
    wix_parent = data.get("wix-parent", "").strip()
    downloads = data.get("downloads", [])

    if not raw_parent:
        console.print("[bold red]'parent' field is missing.[/bold red]")
        sys.exit(1)
    if not wix_parent:
        console.print("[bold red]'wix-parent' field is missing (Wix Media Manager quarter folder name).[/bold red]")
        sys.exit(1)
    if not downloads:
        console.print("[bold red]No downloads found in input JSON.[/bold red]")
        sys.exit(1)

    try:
        parent = resolve_path(raw_parent)
    except FileNotFoundError as e:
        console.print(f"[bold red]{e}[/bold red]")
        sys.exit(1)

    return parent, wix_parent, downloads


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input", required=True, metavar="FILE",
                        help="Path to batch JSON file (same file used by download.py)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would happen without writing to Wix")
    parser.add_argument("--skip-processing", action="store_true",
                        help="Skip image compression and rename (use if already processed)")
    parser.add_argument("--skip-upload", action="store_true",
                        help="Skip Wix upload and collection insert (process images only)")
    args = parser.parse_args()

    console.print("\n[bold]Wix Portfolio Automation — Process & Upload[/bold]\n")

    parent, wix_parent, downloads = load_batch(args.input)

    # ── Validate all entries ───────────────────────────────────────────────────
    projects_ready: list[dict] = []
    any_error = False

    for item in downloads:
        name = item.get("name", "").strip()
        house_type = item.get("house-type", "").strip()

        if not name:
            console.print(f"[red]Skipping entry with missing 'name': {item}[/red]")
            any_error = True
            continue

        if not house_type:
            console.print(f"[red]Skipping '{name}' — 'house-type' is required for upload[/red]")
            any_error = True
            continue

        try:
            collection_id = get_collection_id(house_type)
        except KeyError as e:
            console.print(f"[red]{e}[/red]")
            any_error = True
            continue

        local_folder = parent / name
        if not local_folder.exists():
            console.print(f"[red]Folder not found: {local_folder}[/red]")
            any_error = True
            continue

        projects_ready.append({
            "name":          name,
            "house-type":    house_type,
            "collection_id": collection_id,
            "local_folder":  local_folder,
        })

    if any_error:
        console.print("\n[bold red]Fix the errors above before proceeding.[/bold red]")
        sys.exit(1)

    if not projects_ready:
        console.print("[bold yellow]No valid projects found.[/bold yellow]")
        sys.exit(0)

    # ── Phase 1: Process images ────────────────────────────────────────────────
    if args.skip_processing:
        console.print("[bold cyan]── Phase 1: Processing skipped (--skip-processing) ──[/bold cyan]")
        for proj in projects_ready:
            images = [p for p in proj["local_folder"].iterdir()
                      if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".heic"}
                      and not p.name.startswith("_")]
            proj["image_count"] = len(images)
    else:
        console.print("[bold cyan]── Phase 1: Processing images ──[/bold cyan]")
        for proj in projects_ready:
            final_paths = stage2_process.process_folder(proj["local_folder"], proj["name"])
            proj["image_count"] = len(final_paths)

    # ── Skip upload ───────────────────────────────────────────────────────────
    if args.skip_upload:
        console.print("[bold green]Processing complete. Upload skipped (--skip-upload).[/bold green]")
        sys.exit(0)

    # ── Dry-run preview ────────────────────────────────────────────────────────
    if args.dry_run:
        console.print("\n[bold yellow]Dry run — no uploads will happen.[/bold yellow]")
        for proj in projects_ready:
            console.print(
                f"  {wix_parent} / {proj['name']}  "
                f"({proj['image_count']} images)  ← {proj['local_folder']}"
            )
        sys.exit(0)

    # ── HITL: confirm before touching Wix ─────────────────────────────────────
    console.print("\n[bold cyan]── Phase 2: Upload preview ──[/bold cyan]")

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Wix quarter", min_width=18)
    table.add_column("Project", min_width=35)
    table.add_column("Images", justify="right", width=7)
    table.add_column("Local path")

    for i, proj in enumerate(projects_ready, 1):
        table.add_row(
            str(i),
            wix_parent,
            proj["name"],
            str(proj["image_count"]),
            str(proj["local_folder"]),
        )

    console.print(table)

    answer = questionary.confirm(
        "Upload these projects to Wix?", default=True
    ).ask()
    if not answer:
        console.print("[bold red]Aborted.[/bold red]")
        sys.exit(0)

    # ── Phase 2: Upload ────────────────────────────────────────────────────────
    total_uploaded = 0
    total_inserted = 0
    total_skipped = 0
    failed: list[str] = []

    for proj in projects_ready:
        try:
            results = stage3_upload.upload_project(
                local_folder=proj["local_folder"],
                quarter_name=wix_parent,
                project_name=proj["name"],
            )
        except Exception as e:
            console.print(f"[bold red]Upload failed for '{proj['name']}': {e}[/bold red]")
            failed.append(proj["name"])
            continue

        if not results:
            total_skipped += 1
            continue

        total_uploaded += len(results)
        try:
            item = stage3_upload.insert_collection_item(
                collection_id=proj["collection_id"],
                project_name=proj["name"],
                file_results=results,
            )
            if item:
                total_inserted += 1
        except Exception as e:
            console.print(f"[bold red]Collection insert failed for '{proj['name']}': {e}[/bold red]")
            failed.append(proj["name"])

    parts = []
    if total_uploaded:
        parts.append(f"{total_uploaded} image(s) uploaded")
    if total_inserted:
        parts.append(f"{total_inserted} collection item(s) created")
    if total_skipped:
        parts.append(f"{total_skipped} project(s) skipped (already exist in Wix)")
    if failed:
        parts.append(f"{len(failed)} project(s) failed")

    colour = "red" if failed else "green"
    console.print(f"\n[bold {colour}]Done. {', '.join(parts) if parts else 'Nothing to do.'}[/bold {colour}]")

    if failed:
        console.print("\n[bold red]Failed projects:[/bold red]")
        for name in failed:
            console.print(f"  [red]• {name}[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
