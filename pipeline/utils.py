from pathlib import Path


def _wsl_path(raw: str) -> Path | None:
    """If `raw` looks like a Windows drive path (C:/...), return its /mnt/<drive>/... equivalent."""
    if len(raw) >= 3 and raw[1] == ":" and raw[2] in ("/", "\\"):
        drive = raw[0].lower()
        rest = raw[3:].replace("\\", "/")
        return Path(f"/mnt/{drive}/{rest}")
    return None


def resolve_path(raw: str) -> Path:
    """
    Resolve a local path that may be a Windows path (C:/...) or POSIX path.
    When running under WSL, converts C:/... to /mnt/c/... automatically.
    """
    p = Path(raw)
    if p.exists():
        return p

    wsl = _wsl_path(raw)
    if wsl and wsl.exists():
        return wsl

    raise FileNotFoundError(
        f"Path not found: {raw!r}\n"
        f"  Tried: {p}\n"
        f"  If running under WSL, ensure the Windows drive is mounted at /mnt/<drive>/"
    )


def resolve_or_create_path(raw: str) -> Path:
    """
    Like resolve_path, but creates the directory if it doesn't exist yet instead
    of raising. Still translates C:/... to /mnt/c/... under WSL, so the folder is
    created on the real Windows drive rather than as a literal-colon directory
    relative to the current working directory.
    """
    try:
        return resolve_path(raw)
    except FileNotFoundError:
        pass

    p = _wsl_path(raw) or Path(raw)
    p.mkdir(parents=True, exist_ok=True)
    return p
