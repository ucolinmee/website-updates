"""
Wix Portfolio Automation — upload images from a local folder to Wix Media Manager.

Usage:
    python main.py --input projects.json
    python main.py --input projects.json --dry-run   # show what will be uploaded, no writes

Input JSON format (create one per batch):
    {
      "projects": [
        {
          "parent":       "NEW Q2 2026",
          "project-name": "5 Room Resale - 123 Abc Street",
          "upload-from":  "C:/Users/Colin/Downloads/Q2'26 Updates/5 Room Resale - 123 Abc Street"
        }
      ]
    }

Wix folder structure created:
    <parent> / <project-name> / <images>
"""

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

import questionary

from pipeline import stage6_upload
from pipeline.config import get_collection_id

console = Console()

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".webp"}


def resolve_path(raw: str) -> Path:
    """
    Resolve a local path that may be a Windows path (C:/...) or POSIX path.
    When running under WSL, converts C:/... to /mnt/c/... automatically.
    """
    p = Path(raw)
    if p.exists():
        return p

    # Convert Windows drive path to WSL mount path
    if len(raw) >= 3 and raw[1] == ":" and raw[2] in ("/", "\\"):
        drive = raw[0].lower()
        rest = raw[3:].replace("\\", "/")
        wsl = Path(f"/mnt/{drive}/{rest}")
        if wsl.exists():
            return wsl

    raise FileNotFoundError(
        f"upload-from path not found: {raw!r}\n"
        f"  Tried: {p}\n"
        f"  If running under WSL, ensure the Windows drive is mounted at /mnt/<drive>/"
    )


def load_projects(input_path: str) -> list[dict]:
    path = Path(input_path)
    if not path.exists():
        console.print(f"[bold red]Input file not found: {input_path}[/bold red]")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    projects = data.get("projects", [])
    if not projects:
        console.print("[bold red]No projects found in input JSON.[/bold red]")
        sys.exit(1)
    return projects


def list_images(folder: Path) -> list[Path]:
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS and not p.name.startswith("_")
    )


def checkpoint_pre_upload(projects_ready: list[dict]) -> bool:
    """Show a summary table and ask for confirmation before writing to Wix."""
    console.print("\n[bold cyan]── Upload preview ──[/bold cyan]")

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Quarter folder", min_width=18)
    table.add_column("Project folder", min_width=35)
    table.add_column("Images", justify="right", width=7)
    table.add_column("Local path")

    for i, p in enumerate(projects_ready, 1):
        table.add_row(
            str(i),
            p["parent"],
            p["project-name"],
            str(p["image_count"]),
            str(p["local_folder"]),
        )

    console.print(table)

    answer = questionary.confirm(
        "Upload these projects to Wix Media Manager?", default=True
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
                        help="Path to projects JSON file")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be uploaded without writing to Wix")
    args = parser.parse_args()

    console.print("\n[bold]Wix Portfolio Automation[/bold]\n")

    projects = load_projects(args.input)

    # Resolve and validate all local paths before touching Wix
    projects_ready: list[dict] = []
    any_error = False

    for proj in projects:
        raw_path = proj.get("upload-from", "")
        parent   = proj.get("parent", "").strip()
        name     = proj.get("project-name", "").strip()

        house_type = proj.get("house-type", "").strip()

        if not parent or not name or not house_type:
            console.print(f"[red]Skipping project with missing 'parent', 'project-name', or 'house-type': {proj}[/red]")
            any_error = True
            continue

        try:
            collection_id = get_collection_id(house_type)
        except KeyError as e:
            console.print(f"[red]{e}[/red]")
            any_error = True
            continue

        try:
            local_folder = resolve_path(raw_path)
        except FileNotFoundError as e:
            console.print(f"[red]{e}[/red]")
            any_error = True
            continue

        images = list_images(local_folder)
        if not images:
            console.print(f"[yellow]Warning: no images found in {local_folder} — skipping[/yellow]")
            continue

        projects_ready.append({
            "parent":        parent,
            "project-name":  name,
            "collection_id": collection_id,
            "local_folder":  local_folder,
            "image_count":   len(images),
        })

    if any_error:
        console.print("\n[bold red]Fix the errors above before proceeding.[/bold red]")
        sys.exit(1)

    if not projects_ready:
        console.print("[bold red]No valid projects to upload.[/bold red]")
        sys.exit(1)

    if args.dry_run:
        console.print("\n[bold yellow]Dry run — no uploads will happen.[/bold yellow]")
        for p in projects_ready:
            console.print(f"  {p['parent']} / {p['project-name']}  ({p['image_count']} images)  ← {p['local_folder']}")
        sys.exit(0)

    if not checkpoint_pre_upload(projects_ready):
        sys.exit(0)

    # Upload each project then insert its collection item
    total_uploaded = 0
    total_skipped = 0
    total_inserted = 0
    for proj in projects_ready:
        try:
            results = stage6_upload.upload_project(
                local_folder=proj["local_folder"],
                quarter_name=proj["parent"],
                project_name=proj["project-name"],
            )
            if results:
                total_uploaded += len(results)
                item = stage6_upload.insert_collection_item(
                    collection_id=proj["collection_id"],
                    project_name=proj["project-name"],
                    file_results=results,
                )
                if item:
                    total_inserted += 1
            else:
                total_skipped += 1
        except Exception as e:
            console.print(f"[bold red]Error on '{proj['project-name']}': {e}[/bold red]")
            sys.exit(1)

    parts = []
    if total_uploaded:
        parts.append(f"{total_uploaded} image(s) uploaded")
    if total_inserted:
        parts.append(f"{total_inserted} collection item(s) created")
    if total_skipped:
        parts.append(f"{total_skipped} project(s) skipped (already exist)")
    console.print(f"\n[bold green]Done. {', '.join(parts) if parts else 'Nothing to do.'}[/bold green]")


if __name__ == "__main__":
    main()
