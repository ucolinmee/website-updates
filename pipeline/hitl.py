"""
Human-in-the-loop checkpoint helpers.

Each checkpoint prints a summary, then asks the user to confirm, edit, or abort.
Returns True if the user approves, raises SystemExit on abort.
"""

import json
import os
import subprocess
import sys
import tempfile
from typing import Any

import questionary
from rich.console import Console
from rich.table import Table

console = Console()


def confirm_or_abort(prompt: str) -> bool:
    answer = questionary.confirm(prompt, default=True).ask()
    if answer is None or not answer:
        console.print("[bold red]Aborted.[/bold red]")
        sys.exit(0)
    return True


def checkpoint_job_list(jobs: list[dict]) -> list[dict]:
    """
    Stage 1 HITL: show structured job list, let user confirm or edit.
    Returns the (possibly edited) job list.
    """
    console.print("\n[bold cyan]── Stage 1 checkpoint: Parsed jobs ──[/bold cyan]")

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Type", min_width=12)
    table.add_column("House type", min_width=15)
    table.add_column("Address", min_width=25)
    table.add_column("Drive link")

    for i, job in enumerate(jobs, 1):
        table.add_row(
            str(i),
            job.get("type", ""),
            job.get("house_type", ""),
            job.get("address", ""),
            job.get("drive_link") or "[dim]none[/dim]",
        )

    console.print(table)

    action = questionary.select(
        "How does this look?",
        choices=["Approve and continue", "Edit in $EDITOR", "Abort"],
    ).ask()

    if action is None or action == "Abort":
        console.print("[bold red]Aborted.[/bold red]")
        sys.exit(0)

    if action == "Edit in $EDITOR":
        jobs = _edit_json_in_editor(jobs)
        console.print("[green]Using edited job list.[/green]")

    return jobs


def checkpoint_filter_results(flagged: list[dict]) -> list[dict]:
    """
    Stage 3 HITL: show flagged images, let user confirm or un-flag individual items.
    Returns the final list of images to move to _flagged/ (may be a subset).
    """
    console.print("\n[bold cyan]── Stage 3 checkpoint: Flagged images ──[/bold cyan]")

    if not flagged:
        console.print("[green]No images flagged. Continuing.[/green]")
        return []

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Filename", min_width=30)
    table.add_column("Reason")

    for i, item in enumerate(flagged, 1):
        table.add_row(str(i), item.get("filename", ""), item.get("reason", ""))

    console.print(table)
    console.print(f"\n[yellow]{len(flagged)} image(s) flagged for removal.[/yellow]")
    console.print("Flagged images will be moved to [dim]_flagged/[/dim] — not deleted.")

    action = questionary.select(
        "What would you like to do?",
        choices=[
            "Move all flagged to _flagged/ and continue",
            "Review individually",
            "Keep everything (skip all flagging)",
            "Abort",
        ],
    ).ask()

    if action is None or action == "Abort":
        console.print("[bold red]Aborted.[/bold red]")
        sys.exit(0)

    if action == "Keep everything (skip all flagging)":
        return []

    if action == "Review individually":
        to_move = []
        for item in flagged:
            keep = questionary.confirm(
                f"Move '{item['filename']}' to _flagged/? ({item.get('reason', '')})",
                default=True,
            ).ask()
            if keep:
                to_move.append(item)
        return to_move

    return flagged


def checkpoint_cover_image(candidates: list[dict]) -> str:
    """
    Stage 5 HITL: show ranked cover image candidates, user picks one.
    Returns the filename of the chosen cover image.
    """
    console.print("\n[bold cyan]── Stage 5 checkpoint: Cover image selection ──[/bold cyan]")

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("Rank", style="dim", width=5)
    table.add_column("Filename", min_width=30)
    table.add_column("Reason")

    for item in candidates:
        table.add_row(str(item.get("rank", "?")), item.get("filename", ""), item.get("reason", ""))

    console.print(table)

    choices = [c["filename"] for c in candidates]
    chosen = questionary.select("Pick the cover image (will be renamed to start1.jpg):", choices=choices).ask()

    if chosen is None:
        console.print("[bold red]Aborted.[/bold red]")
        sys.exit(0)

    console.print(f"[green]Selected: {chosen}[/green]")
    return chosen


def checkpoint_pre_upload(house_type: str, address: str, image_paths: list[str], collection_id: str) -> None:
    """
    Stage 6 HITL: final confirmation before touching Wix.
    """
    console.print("\n[bold cyan]── Stage 6 checkpoint: Pre-upload review ──[/bold cyan]")
    console.print(f"  Collection ID : [bold]{collection_id}[/bold]")
    console.print(f"  House type    : [bold]{house_type}[/bold]")
    console.print(f"  Address       : [bold]{address}[/bold]")
    console.print(f"  Images        : [bold]{len(image_paths)}[/bold] file(s)")

    confirm_or_abort("Upload to Wix now? This will modify the live site.")


def _edit_json_in_editor(data: Any) -> Any:
    editor = os.environ.get("EDITOR", "notepad")
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        tmp_path = f.name

    try:
        subprocess.run([editor, tmp_path], check=True)
        with open(tmp_path, encoding="utf-8") as f:
            return json.load(f)
    finally:
        os.unlink(tmp_path)
