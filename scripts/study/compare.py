"""compare.py [--paired] PREFIX CONTROL ARM...: arms of the unseen-worlds test against a control.

Reads PREFIX + NAME + "-sSEED.jsonl", one line per life, as written by study7m.py.
Prints each arm's means, then arm minus control with a 95% range from 2000 resamples.

Without --paired the arms are separately trained agents: worlds are resampled once for both
sides and seeds for each side on its own (final26.py, which this reproduces digit for digit).
With --paired both sides are the same agents under a different test setting (a rule, an expert
switched off, a shuffled router): seeds and worlds are resampled together and each life is
compared with the same seed's life in the same world (sum7.py).

compare.py --check runs the self-check.
"""

import glob
import json
import random
import re
import sys

MEASURES = ("hm1", "past", "hm2", "died", "stall", "crash", "kills", "bombs", "ratio")
MINES_FLOOR = 1024  # first Holy Mountain; bombs below it are not counted
SELF_HIT = 0.3  # health lost while an own bomb was live
RESAMPLES = 2000


def life(r):
    bombs = [b for b in r["bombs"] if b[2] < MINES_FLOOR]
    return {
        "hm1": r["maxy"] > MINES_FLOOR,
        "past": r["maxy"] > 1500,
        "hm2": r["maxy"] > 2600,
        "died": r["reason"] == "died",
        "stall": r["reason"] == "stalled",
        "crash": r["reason"] not in ("died", "stalled"),
        "kills": sum(k for _, k in r["kills"]),
        "bombs": len(bombs),
        "selfhits": sum(b[8] > SELF_HIT for b in bombs),
    }


def load(prefix, name):
    """{seed: {world: life}} and the number of unreadable or failed lines"""
    seeds, bad = {}, 0
    for path in sorted(glob.glob(f"{glob.escape(prefix + name)}-s*.jsonl")):
        seed = int(re.search(r"-s(\d+)\.jsonl$", path).group(1))
        for line in open(path, errors="replace"):
            try:
                r = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if "err" in r:
                bad += 1
            elif not r.get("wipe"):
                seeds.setdefault(seed, {})[r["world"]] = life(r)
    return seeds, bad


def stat(arm, seeds, worlds, k):
    lives = [arm[s][w] for s in seeds for w in worlds if w in arm[s]]
    if k == "ratio":
        return sum(r["selfhits"] for r in lives) / max(1, sum(r["bombs"] for r in lives))
    return sum(r[k] for r in lives) / max(1, len(lives))


def unpaired(arm, control, worlds, k):
    a, b = sorted(arm), sorted(control)
    rnd, out = random.Random(1), []
    for _ in range(RESAMPLES):
        ws = rnd.choices(worlds, k=len(worlds))
        x = stat(arm, rnd.choices(a, k=len(a)), ws, k)
        out.append(x - stat(control, rnd.choices(b, k=len(b)), ws, k))
    return stat(arm, a, worlds, k) - stat(control, b, worlds, k), sorted(out)


def paired(arm, control, worlds, k):
    seeds = sorted(set(arm) & set(control))
    both = lambda s, w: w in arm[s] and w in control[s]  # noqa: E731
    cut = lambda t, ss, ws: {s: {w: t[s][w] for w in ws if both(s, w)} for s in ss}  # noqa: E731
    rnd, out = random.Random(1), []
    for _ in range(RESAMPLES):
        ss, ws = rnd.choices(seeds, k=len(seeds)), rnd.choices(worlds, k=len(worlds))
        out.append(stat(cut(arm, ss, ws), ss, ws, k) - stat(cut(control, ss, ws), ss, ws, k))
    a, b = cut(arm, seeds, worlds), cut(control, seeds, worlds)
    return stat(a, seeds, worlds, k) - stat(b, seeds, worlds, k), sorted(out)


def report(prefix, names, *, pair):
    arms = {}
    for name in names:
        arms[name], bad = load(prefix, name)
        if not arms[name]:
            sys.exit(f"no lives in {prefix}{name}-s*.jsonl")
        per_seed = [len(t) for _, t in sorted(arms[name].items())]
        print(f"{name}: seeds {sorted(arms[name])}, lives per seed {per_seed}, bad lines {bad}")
    worlds = sorted({w for arm in arms.values() for t in arm.values() for w in t})
    print(f"{len(worlds)} worlds, {'paired' if pair else 'unpaired'}")
    for name, arm in arms.items():
        means = " ".join(f"{k} {stat(arm, sorted(arm), worlds, k):.3f}" for k in MEASURES)
        by_seed = [round(stat(arm, [s], worlds, "hm1"), 2) for s in sorted(arm)]
        print(f"{name:12} {means} | hm1 by seed {by_seed}")
    control = arms[names[0]]
    lo, hi = RESAMPLES // 40, RESAMPLES - RESAMPLES // 40 - 1
    for name in names[1:]:
        for k in MEASURES:
            d, out = (paired if pair else unpaired)(arms[name], control, worlds, k)
            print(f"{name:12} {k:6} {d:+.3f} [{out[lo]:+.3f}, {out[hi]:+.3f}]")


def check():
    rnd = random.Random(0)

    def lives(p):
        reach = [rnd.random() < p for _ in range(96)]
        return {w: {**dict.fromkeys(MEASURES, 0), "selfhits": 0, "hm1": hit} for w, hit in enumerate(reach)}

    base = {s: lives(0.2) for s in range(10)}
    better = {s: lives(0.5) for s in range(10)}
    worlds = list(range(96))
    for compare in (unpaired, paired):
        d, out = compare(better, base, worlds, "hm1")
        assert 0.2 < d < 0.4 and out[50] > 0, (compare.__name__, d, out[50])
        d, out = compare(base, base, worlds, "hm1")
        assert d == 0, (compare.__name__, d)
    assert paired(base, base, worlds, "hm1")[1][-1] == 0  # the same lives never differ
    a, b = unpaired(base, base, worlds, "hm1")[1][50], unpaired(base, base, worlds, "hm1")[1][1949]
    assert a < 0 < b, (a, b)  # seeds are resampled apart, so the range has width
    print("ok")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--check" in sys.argv:
        check()
    elif len(args) < 3:
        sys.exit(__doc__)
    else:
        report(args[0], args[1:], pair="--paired" in sys.argv)
