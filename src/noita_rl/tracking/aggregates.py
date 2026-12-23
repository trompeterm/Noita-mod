"""Windowed aggregates from episodes.csv-shaped rows for MLflow metrics."""

from __future__ import annotations

from collections import Counter, defaultdict

from noita_rl.compare import by_difficulty


def _float(row: dict, key: str, default: float = 0.0) -> float:
    raw = row.get(key)
    if raw in (None, ""):
        return default
    return float(raw)


def _int(row: dict, key: str, default: int = 0) -> int:
    raw = row.get(key)
    if raw in (None, ""):
        return default
    return int(float(raw))


def episode_row_from_info(info: dict, episode_return: float, length: int, step: int, episode: int) -> dict:
    return {
        "episode": str(episode),
        "step": str(step),
        "room": str(info.get("room", "")),
        "is_success": "True" if info.get("is_success") else "False",
        "return": str(round(float(episode_return), 6)),
        "length": str(length),
        "reason": str(info.get("reason", "")),
        "difficulty": str(info.get("difficulty", "")) if info.get("difficulty") not in (None, "") else "",
        "skill": str(info.get("skill", "")),
        "room_try": str(info.get("room_try", "")),
        "room_done": str(info.get("room_done", "")),
        "damage_taken": str(info.get("damage_taken", "")),
        "mix": str(info.get("mix", "")),
        "natural": str(info.get("natural", "")),
        "replay": str(info.get("replay", "")),
    }


def log_aggregate_metrics(rows: list[dict], step: int, log_metric) -> None:
    """Log summary metrics at `step` from the last window of episode rows."""
    if not rows:
        return
    successes = sum(r["is_success"] == "True" for r in rows)
    log_metric("success_rate", successes / len(rows), step)
    log_metric("mean_return", sum(_float(r, "return") for r in rows) / len(rows), step)
    finished = [r for r in rows if str(r.get("room_done")) == "True"]
    if finished:
        tries = [_int(r, "room_try", 1) for r in finished]
        log_metric("mean_attempts_finished_rooms", sum(tries) / len(tries), step)
    damages = [_float(r, "damage_taken") for r in rows if r.get("damage_taken") not in (None, "")]
    if damages:
        log_metric("mean_damage_taken", sum(damages) / len(damages), step)
    success_diffs = [_float(r, "difficulty") for r in rows if r["is_success"] == "True" and r.get("difficulty")]
    if success_diffs:
        log_metric("highest_difficulty_completed", max(success_diffs), step)
    first_try = [r for r in rows if r.get("room_try") in ("1", 1) and r["is_success"] == "True"]
    tried = [r for r in rows if r.get("room_try") in ("1", 1)]
    if tried:
        log_metric("first_try_success_rate", len(first_try) / len(tried), step)
    giveups = [r for r in rows if r.get("room_done") == "True" and r["is_success"] != "True"]
    if finished:
        log_metric("give_up_rate", len(giveups) / len(finished), step)
    for reason, count in Counter(r.get("reason", "?") for r in rows).items():
        log_metric(f"reason/{reason}", count / len(rows), step)
    bins = by_difficulty(rows)
    for start, (wins, total) in bins.items():
        log_metric(f"success/difficulty_{start:.1f}", wins / total, step)
        attempts_in_bin = [r for r in finished if r.get("difficulty") not in (None, "")
                           and abs(_float(r, "difficulty") - start) < 0.11]
        if attempts_in_bin:
            log_metric(f"attempts/difficulty_{start:.1f}",
                         sum(_int(r, "room_try", 1) for r in attempts_in_bin) / len(attempts_in_bin), step)
        dmg_bin = [_float(r, "damage_taken") for r in rows
                   if r.get("difficulty") not in (None, "") and abs(_float(r, "difficulty") - start) < 0.11
                   and r.get("damage_taken") not in (None, "")]
        if dmg_bin:
            log_metric(f"damage/difficulty_{start:.1f}", sum(dmg_bin) / len(dmg_bin), step)
    by_skill: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        if row.get("skill"):
            by_skill[row["skill"]].append(row["is_success"] == "True")
    for skill, outcomes in by_skill.items():
        log_metric(f"success/skill_{skill}", sum(outcomes) / len(outcomes), step)