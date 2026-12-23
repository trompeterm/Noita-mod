import json
from dataclasses import dataclass
from pathlib import Path

from noita_rl.journal.rows import by_difficulty as difficulty_bins
from noita_rl.journal.rows import read_rows


@dataclass(frozen=True, slots=True)
class ReasonStats:
    reason: str
    count: int
    successes: int
    mean_return: float
    mean_length: float

    @property
    def success_rate(self) -> float:
        return self.successes / self.count if self.count else 0.0


def grouped_stats(rows: list[dict[str, str]], field: str) -> list[ReasonStats]:
    groups: dict[str, list[tuple[float, float, bool]]] = {}
    for row in rows:
        key = row.get(field) or "unknown"
        ret = float(row["return"]) if row.get("return") not in (None, "") else 0.0
        length = float(row["length"]) if row.get("length") not in (None, "") else 0.0
        success = row.get("is_success") == "True"
        groups.setdefault(key, []).append((ret, length, success))
    stats: list[ReasonStats] = []
    for key, items in sorted(groups.items()):
        n = len(items)
        stats.append(
            ReasonStats(
                reason=key,
                count=n,
                successes=sum(1 for _, _, success in items if success),
                mean_return=sum(ret for ret, _, _ in items) / n,
                mean_length=sum(length for _, length, _ in items) / n,
            )
        )
    return stats


def reason_stats(rows: list[dict[str, str]]) -> list[ReasonStats]:
    return grouped_stats(rows, "reason")


def _print_groups(title: str, stats: list[ReasonStats]) -> None:
    if not stats:
        return
    print(f"\n{title}:")
    print(f"  {'name':<12} {'n':>6} {'success':>8} {'return':>10} {'length':>10}")
    for row in stats:
        print(
            f"  {row.reason:<12} {row.count:>6} {row.success_rate:>8.1%} "
            f"{row.mean_return:>10.3f} {row.mean_length:>10.1f}"
        )


def compare(*runs: Path, last: int = 100, by_difficulty: bool = False) -> int:
    summaries = [summarize(path, last) for path in runs if path.is_dir()]
    if not summaries:
        print("No run directories given.")
        return 1
    header = (
        f"{'run':<36} {'agent':<10} {'git':<14} {'env':<6} {'steps':>8} {'episodes':>8} "
        f"{'success':>8} {f'last {last}':>8} {'return':>8} {'depth>=1':>8} "
        f"{'maxd':>5} {'mean_y':>8} {'max_y':>8} {'rooms':>5}"
    )
    print(header)
    print("-" * len(header))
    for s in sorted(summaries, key=lambda s: s["recent_success"], reverse=True):
        cleared = s["cleared_rooms"]
        print(
            f"{s['run'][:36]:<36} {s['agent']:<10} {s['git']:<14} {s['env']:<6} "
            f"{s['steps']:>8} {s['episodes']:>8} {s['success']:>8.1%} "
            f"{s['recent_success']:>8.1%} {s['recent_return']:>8.2f} "
            f"{s['depth_ge1']:>8.1%} {s['max_depth']:>5} {s['mean_y']:>8.1f} "
            f"{s['max_y']:>8.1f} {cleared:>5}"
        )
    print(
        f"\n'last {last}': success rate over each run's last {last} episodes; "
        "'return': their mean return; 'depth>=1': packet depth (mines entry); "
        "'maxd': max depth; 'mean_y'/'max_y': episode-end y; "
        "'rooms': distinct successful room names. git is config.json."
    )
    for s in summaries:
        _print_groups(f"{s['run']} by reason", s["reasons"])
        _print_groups(f"{s['run']} by skill", s["skills"])
    if by_difficulty:
        starts = [round(i / 10, 1) for i in range(10)]
        print(f"\nSuccess by difficulty, last {last} episodes (episodes in brackets):")
        print(f"{'run':<24} " + " ".join(f"{f'{s:.1f}-{s + 0.1:.1f}':>11}" for s in starts))
        for path in runs:
            if not path.is_dir() or not (path / "episodes.csv").is_file():
                continue
            bins = difficulty_bins(read_rows(path / "episodes.csv")[-last:])
            cells = []
            for start in starts:
                wins, total = bins.get(start, (0, 0))
                cells.append("-" if total == 0 else f"{wins / total:.0%} ({total})")
            print(f"{path.name:<24} " + " ".join(f"{cell:>11}" for cell in cells))
    return 0


def summarize(run: Path, last: int) -> dict:
    config = {}
    if (run / "config.json").is_file():
        config = json.loads((run / "config.json").read_text(encoding="utf-8"))
    rows = read_rows(run / "episodes.csv") if (run / "episodes.csv").is_file() else []
    recent = rows[-last:]

    def rate(items: list[dict[str, str]]) -> float:
        return sum(r["is_success"] == "True" for r in items) / len(items) if items else 0.0

    def mean_return(items: list[dict[str, str]]) -> float:
        return sum(float(r["return"]) for r in items) / len(items) if items else 0.0

    def depths(items: list[dict[str, str]]) -> list[int]:
        out: list[int] = []
        for row in items:
            raw = row.get("depth")
            if raw in (None, ""):
                continue
            out.append(int(float(raw)))
        return out

    depth_vals = depths(rows)
    ys: list[float] = []
    for row in rows:
        raw_y = row.get("y")
        if raw_y not in (None, ""):
            ys.append(float(raw_y))
    cleared = {
        r.get("room") or r.get("skill")
        for r in rows
        if r["is_success"] == "True" and (r.get("room") or r.get("skill"))
    }
    git = str(config.get("git") or "")
    return {
        "run": run.name,
        "agent": config.get("agent", "?"),
        "git": git[:14] if git else "?",
        "env": config.get("env", "?"),
        "steps": int(rows[-1]["step"]) if rows else 0,
        "episodes": len(rows),
        "success": rate(rows),
        "recent_success": rate(recent),
        "recent_return": mean_return(recent),
        "depth_ge1": (sum(d >= 1 for d in depth_vals) / len(depth_vals) if depth_vals else 0.0),
        "max_depth": max(depth_vals) if depth_vals else 0,
        "mean_y": sum(ys) / len(ys) if ys else 0.0,
        "max_y": max(ys) if ys else 0.0,
        "cleared_rooms": len(cleared),
        "reasons": reason_stats(rows),
        "skills": grouped_stats(rows, "skill") if rows and "skill" in rows[0] else [],
    }
