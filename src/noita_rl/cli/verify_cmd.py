import json
import os
from pathlib import Path

from noita_rl import verify as verify_suite
from noita_rl.cli.debug import BUILTIN_DUMP_COURSES, dump_obs_all
from noita_rl.cli.paths import RunKind, new_run, under_output


def verify(
    *,
    headless: bool = False,
    workdir: str | None = None,
    output: Path | None = None,
) -> int:
    if verify_suite.main() != 0:
        return 1
    if not headless:
        return 0
    work = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not work:
        print("verify --headless needs NOITA_WORKDIR or --workdir")
        return 1
    out = under_output(output) if output is not None else new_run(RunKind.VERIFY)
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(
        json.dumps(
            {
                "kind": RunKind.VERIFY,
                "courses": list(BUILTIN_DUMP_COURSES),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return dump_obs_all(workdir=work, output=out)
