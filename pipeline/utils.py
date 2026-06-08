from pathlib import Path


def resolve_path(raw: str) -> Path:
    """
    Resolve a local path that may be a Windows path (C:/...) or POSIX path.
    When running under WSL, converts C:/... to /mnt/c/... automatically.
    """
    p = Path(raw)
    if p.exists():
        return p

    if len(raw) >= 3 and raw[1] == ":" and raw[2] in ("/", "\\"):
        drive = raw[0].lower()
        rest = raw[3:].replace("\\", "/")
        wsl = Path(f"/mnt/{drive}/{rest}")
        if wsl.exists():
            return wsl

    raise FileNotFoundError(
        f"Path not found: {raw!r}\n"
        f"  Tried: {p}\n"
        f"  If running under WSL, ensure the Windows drive is mounted at /mnt/<drive>/"
    )
