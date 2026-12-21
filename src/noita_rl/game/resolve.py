import os
from pathlib import Path

_SHARED = Path("/data/ai_club/noita-rl")


def resolve_game_dir(explicit: str | Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    candidates.extend(
        Path(raw) for raw in (os.environ.get("NOITA_GAME_DIR"), os.environ.get("GAME")) if raw
    )
    candidates.append(Path.home() / "noita" / "game")
    shared = os.environ.get("NOITA_SHARED")
    candidates.append(Path(shared) / "game" if shared else _SHARED / "game")
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if (resolved / "noita.exe").is_file():
            return resolved
    shared = Path(os.environ.get("NOITA_SHARED", _SHARED))
    msg = (
        "No Noita install with noita.exe. "
        f"Unpack noita-game.tar.gz to ~/noita/game or {shared / 'game'} "
        "(bash rosie setup-game on Rosie)."
    )
    raise FileNotFoundError(msg)
