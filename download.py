"""
Wix Portfolio Automation — download images from source links into local folders.

Usage:
    python download.py --input batch.json
    python download.py --input batch.json --dry-run   # preview without downloading

Input JSON format (same file used by main.py):
    {
      "parent":     "C:/Users/Colin/Downloads/Q2'26 Updates",
      "wix-parent": "Q2 2026",
      "downloads": [
        {
          "name":       "5 Room Resale - 123 Abc Street",
          "house-type": "5 Room Resale",
          "type":       "g-drive",
          "link":       "https://drive.google.com/drive/folders/..."
        },
        {
          "name":       "Resale EM - 456 Sengkang Road",
          "house-type": "Executive Maisonette",
          "type":       "focal",
          "link":       "https://focalcollective.pixieset.com/...",
          "pin":        1234
        }
      ]
    }

Supported types:
    g-drive   Google Drive folder (downloads from the 'Edited with Logo' subfolder)
    focal     Focal Collective gallery (Playwright + stealth, requires FOCAL_DOWNLOAD_EMAIL in .env)

Downloaded files are placed in:
    <parent>/<name>/
"""

import argparse
import json
import sys
from pathlib import Path

import questionary
from rich.console import Console
from rich.table import Table

from pipeline import stage1a_gdrive
from pipeline.utils import resolve_path

console = Console()


def load_batch(input_path: str) -> tuple[Path, list[dict]]:
    path = Path(input_path)
    if not path.exists():
        console.print(f"[bold red]Input file not found: {input_path}[/bold red]")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    raw_parent = data.get("parent", "").strip()
    if not raw_parent:
        console.print("[bold red]'parent' field is missing from the input JSON.[/bold red]")
        sys.exit(1)

    downloads = data.get("downloads", [])
    if not downloads:
        console.print("[bold red]No downloads found in input JSON.[/bold red]")
        sys.exit(1)

    try:
        parent = resolve_path(raw_parent)
    except FileNotFoundError:
        # Parent doesn't exist yet — create it rather than aborting
        parent = Path(raw_parent)
        parent.mkdir(parents=True, exist_ok=True)

    return parent, downloads


def checkpoint_pre_download(items_ready: list[dict]) -> bool:
    console.print("\n[bold cyan]── Download preview ──[/bold cyan]")

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Name", min_width=35)
    table.add_column("Type", width=8)
    table.add_column("Destination")

    for i, item in enumerate(items_ready, 1):
        table.add_row(
            str(i),
            item["name"],
            item["type"],
            str(item["dest"]),
        )

    console.print(table)

    answer = questionary.confirm(
        "Download these projects?", default=True
    ).ask()

    if not answer:
        console.print("[bold red]Aborted.[/bold red]")
        return False
    return True


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input", required=True, metavar="FILE",
                        help="Path to download-spec JSON file")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be downloaded without fetching anything")
    args = parser.parse_args()

    console.print("\n[bold]Wix Portfolio Automation — Download[/bold]\n")

    parent, downloads = load_batch(args.input)

    items_ready: list[dict] = []
    any_error = False

    for item in downloads:
        name = item.get("name", "").strip()
        type_ = item.get("type", "").strip()
        link = item.get("link", "").strip()

        if not name or not type_ or not link:
            console.print(f"[red]Skipping entry with missing name/type/link: {item}[/red]")
            any_error = True
            continue

        if type_ == "focal":
            if not item.get("pin"):
                console.print(f"[red]Skipping '{name}' — 'pin' field is required for focal downloads[/red]")
                any_error = True
                continue
            items_ready.append({
                "name": name,
                "type": type_,
                "link": link,
                "pin":  item.get("pin"),
                "dest": parent / name,
            })
            continue

        if type_ != "g-drive":
            console.print(f"[yellow]Skipping '{name}' — unknown type '{type_}'[/yellow]")
            continue

        items_ready.append({
            "name":  name,
            "type":  type_,
            "link":  link,
            "dest":  parent / name,
        })

    if any_error:
        console.print("\n[bold red]Fix the errors above before proceeding.[/bold red]")
        sys.exit(1)

    if not items_ready:
        console.print("[bold yellow]No downloadable projects after filtering.[/bold yellow]")
        sys.exit(0)

    if args.dry_run:
        console.print("\n[bold yellow]Dry run — no downloads will happen.[/bold yellow]")
        for item in items_ready:
            console.print(f"  {item['name']}  ({item['type']})  → {item['dest']}")
        sys.exit(0)

    if not checkpoint_pre_download(items_ready):
        sys.exit(0)

    total_downloaded = 0
    total_skipped = 0
    failed: list[str] = []

    for item in items_ready:
        try:
            if item["type"] == "g-drive":
                new_files = stage1a_gdrive.download_from_spec(
                    spec={"name": item["name"], "type": item["type"], "link": item["link"]},
                    dest_parent=parent,
                )
            elif item["type"] == "focal":
                from pipeline import stage1b_focal
                new_files = stage1b_focal.download_from_focal(
                    spec={"name": item["name"], "link": item["link"], "pin": item["pin"]},
                    dest_parent=parent,
                )
            else:
                console.print(f"[yellow]Unknown type '{item['type']}' for '{item['name']}' — skipping[/yellow]")
                new_files = []

            if new_files:
                total_downloaded += len(new_files)
            else:
                total_skipped += 1
        except Exception as e:
            console.print(f"[bold red]Error downloading '{item['name']}': {e}[/bold red]")
            failed.append(item["name"])

    parts = []
    if total_downloaded:
        parts.append(f"{total_downloaded} image(s) downloaded")
    if total_skipped:
        parts.append(f"{total_skipped} project(s) already fully downloaded")
    if failed:
        parts.append(f"{len(failed)} project(s) failed")

    colour = "red" if failed else "green"
    console.print(f"\n[bold {colour}]Done. {', '.join(parts) if parts else 'Nothing new to download.'}[/bold {colour}]")

    if failed:
        console.print("\n[bold red]Failed projects:[/bold red]")
        for name in failed:
            console.print(f"  [red]• {name}[/red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
