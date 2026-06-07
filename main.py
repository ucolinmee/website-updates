"""
Wix Portfolio Automation — CLI orchestrator.

Usage:
    python main.py --batch "Q2'26 Updates" --messages messages.txt
    python main.py --batch "Q2'26 Updates" --messages messages.txt --start-from 3

Stages:
    1  ingest    WhatsApp message → structured job list (LLM)
    2  fetch     Google Drive download
    3  filter    Perceptual dedup + vision filter
    4  process   Compress + sequential rename
    5  cover     LLM cover image ranking + human pick
    6  upload    Wix Media Manager + Data Collections upload

Use --start-from <N> to resume from a specific stage using sidecar JSON files
that were written in a previous run.
"""

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console

from pipeline import (
    stage1_ingest,
    stage2_fetch,
    stage3_filter,
    stage4_process,
    stage5_cover,
    stage6_upload,
    hitl,
)

console = Console()

DATA_ROOT = "data"


def load_sidecar(batch_dir: Path, name: str) -> dict | list:
    path = batch_dir / name
    if not path.exists():
        console.print(f"[bold red]Sidecar not found: {path}[/bold red]")
        console.print("Run from an earlier stage to generate it.")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_sidecar(batch_dir: Path, name: str, data: dict | list) -> None:
    batch_dir.mkdir(parents=True, exist_ok=True)
    path = batch_dir / name
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def run_stage1(batch_label: str, messages_file: str, batch_dir: Path) -> list[dict]:
    console.rule("[bold cyan]Stage 1 — Ingest[/bold cyan]")
    raw_text = Path(messages_file).read_text(encoding="utf-8")
    console.print("Parsing WhatsApp message with Claude...")
    jobs = stage1_ingest.parse_whatsapp_message(raw_text)
    jobs = hitl.checkpoint_job_list(jobs)
    save_sidecar(batch_dir, "jobs.json", jobs)
    console.print(f"[green]Stage 1 complete. {len(jobs)} job(s). Saved to jobs.json[/green]")
    return jobs


def run_stage2(batch_label: str, batch_dir: Path, jobs: list[dict]) -> dict[str, str]:
    console.rule("[bold cyan]Stage 2 — Fetch[/bold cyan]")
    folder_map = stage2_fetch.fetch_all_jobs(jobs, batch_label, DATA_ROOT)
    serialisable = {addr: str(p) for addr, p in folder_map.items()}
    save_sidecar(batch_dir, "folders.json", serialisable)
    console.print(f"[green]Stage 2 complete. {len(folder_map)} folder(s) downloaded.[/green]")
    return serialisable


def run_stage3(batch_dir: Path, folder_map: dict[str, str], jobs: list[dict]) -> None:
    console.rule("[bold cyan]Stage 3 — Filter[/bold cyan]")
    for job in jobs:
        if job.get("type") != "new_project" or not job.get("drive_link"):
            continue
        folder_str = folder_map.get(job["address"])
        if not folder_str:
            console.print(f"[yellow]No folder found for {job['address']} — skipping filter[/yellow]")
            continue
        folder = Path(folder_str)
        _, flagged = stage3_filter.filter_folder(folder)
        to_move = hitl.checkpoint_filter_results(flagged)
        stage3_filter.apply_filter_decisions(folder, to_move)
    console.print("[green]Stage 3 complete.[/green]")


def run_stage5(folder_map: dict[str, str], jobs: list[dict]) -> None:
    console.rule("[bold cyan]Stage 5 — Cover image[/bold cyan]")
    for job in jobs:
        if job.get("type") != "new_project" or not job.get("drive_link"):
            continue
        folder_str = folder_map.get(job["address"])
        if not folder_str:
            continue
        folder = Path(folder_str)
        candidates = stage5_cover.rank_cover_candidates(folder)
        chosen = hitl.checkpoint_cover_image(candidates)
        stage5_cover.set_cover_image(folder, chosen)
    console.print("[green]Stage 5 complete.[/green]")


def run_stage4(folder_map: dict[str, str], jobs: list[dict]) -> None:
    console.rule("[bold cyan]Stage 4 — Process[/bold cyan]")
    for job in jobs:
        if job.get("type") != "new_project" or not job.get("drive_link"):
            continue
        folder_str = folder_map.get(job["address"])
        if not folder_str:
            continue
        stage4_process.process_folder(folder_str, job["house_type"], job["address"])
    console.print("[green]Stage 4 complete.[/green]")


def run_stage6(folder_map: dict[str, str], jobs: list[dict]) -> None:
    console.rule("[bold cyan]Stage 6 — Upload[/bold cyan]")
    for job in jobs:
        if job.get("type") != "new_project" or not job.get("drive_link"):
            continue
        folder_str = folder_map.get(job["address"])
        if not folder_str:
            continue
        folder = Path(folder_str)
        hitl.checkpoint_pre_upload(
            house_type=job["house_type"],
            address=job["address"],
            image_paths=sorted(str(p) for p in folder.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"} and not p.name.startswith("_")),
            collection_id=stage6_upload.COLLECTION_IDS.get(job["house_type"], "(not configured)"),
        )
        stage6_upload.upload_folder(folder, job["house_type"], job["address"])
    console.print("[green]Stage 6 complete. All images uploaded to Wix.[/green]")


def main():
    parser = argparse.ArgumentParser(
        description="Wix portfolio automation pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--batch", required=True, help="Batch label, e.g. \"Q2'26 Updates\"")
    parser.add_argument("--messages", help="Path to WhatsApp message .txt file (required for stage 1)")
    parser.add_argument(
        "--start-from",
        type=int,
        default=1,
        metavar="N",
        choices=range(1, 7),
        help="Resume from stage N (1–6). Earlier stage sidecars must exist.",
    )
    args = parser.parse_args()

    batch_label = args.batch
    start_from = args.start_from
    batch_dir = Path(DATA_ROOT) / batch_label / "_pipeline"

    console.print(f"\n[bold]Wix Portfolio Automation[/bold]  batch=[cyan]{batch_label}[/cyan]  start-from=[cyan]{start_from}[/cyan]\n")

    # ── Stage 1 ───────────────────────────────────────────────────────────────
    if start_from <= 1:
        if not args.messages:
            console.print("[bold red]--messages is required when starting from stage 1[/bold red]")
            sys.exit(1)
        jobs = run_stage1(batch_label, args.messages, batch_dir)
    else:
        jobs = load_sidecar(batch_dir, "jobs.json")

    # ── Stage 2 ───────────────────────────────────────────────────────────────
    if start_from <= 2:
        folder_map = run_stage2(batch_label, batch_dir, jobs)
    else:
        folder_map = load_sidecar(batch_dir, "folders.json")

    # ── Stage 3 ───────────────────────────────────────────────────────────────
    if start_from <= 3:
        run_stage3(batch_dir, folder_map, jobs)

    # ── Stage 5 (cover) runs BEFORE stage 4 (rename) ─────────────────────────
    if start_from <= 5:
        run_stage5(folder_map, jobs)

    # ── Stage 4 ───────────────────────────────────────────────────────────────
    if start_from <= 4:
        run_stage4(folder_map, jobs)

    # ── Stage 6 ───────────────────────────────────────────────────────────────
    if start_from <= 6:
        run_stage6(folder_map, jobs)

    console.print("\n[bold green]Pipeline complete.[/bold green]")


if __name__ == "__main__":
    main()
