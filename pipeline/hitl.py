"""
Human-in-the-loop checkpoint helpers.
"""

import sys

import questionary
from rich.console import Console

console = Console()


def confirm_or_abort(prompt: str) -> bool:
    answer = questionary.confirm(prompt, default=True).ask()
    if answer is None or not answer:
        console.print("[bold red]Aborted.[/bold red]")
        sys.exit(0)
    return True
