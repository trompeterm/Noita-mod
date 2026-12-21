import os
from pathlib import Path

_SHARED = Path("/data/ai_club/noita-rl")


def resolve_game_dir(explicit: str | Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    for raw in (os.environ.get("NOITA_GAME_DIR"), os.environ.get("GAME")):
        if raw:
            candidates.append(Path(raw))
    candidates.append(Path.home() / "noita" / "game")
    shared = os.environ.get("NOITA_SHARED")
    candidates.append(Path(shared) / "game" if shared else _SHARED / "game")
    seen: set[Path] = set()
    for path in candidates:
        path = path.resolve()
        if path in seen:
            continue
        seen.add(path)
        if (path / "noita.exe").is_file():
            return path
    shared = Path(os.environ.get("NOITA_SHARED", _SHARED))
    raise FileNotFoundError(
        "No Noita install with noita.exe. "
        f"Unpack noita-game.tar.gz to ~/noita/game or {shared / 'game'} "
        "(bash rosie setup-game on Rosie)."
    )
