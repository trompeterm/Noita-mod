import os
from pathlib import Path

from noita_rl import verify as verify_suite
from noita_rl.cli.debug import dump_obs_all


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
    return dump_obs_all(workdir=work, output=output)
