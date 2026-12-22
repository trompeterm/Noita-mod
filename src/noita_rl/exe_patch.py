"""Small patches to a private copy of noita.exe, for training faster than real time.

Noita's main loop (0xddb860) runs one fixed 1/60 s update per frame, draws, shows the frame,
then waits until 1/60 s of real time has passed. The update's time step comes from the
framerate setting, not from the clock, so without the wait the same frames just come sooner.
(Raising the framerate setting instead shrinks the time step and changes the game.)
"""

from __future__ import annotations

from collections.abc import Iterable

# name: (bytes around the patch, which must occur exactly once; what replaces them)
PATCHES = {
    # 0xddb9cd: "if the frame took less than 1/60 s, wait": never wait.
    "nowait": ("66 0f 2f d0 76 67 8b 07", "66 0f 2f d0 eb 67 8b 07"),
    # 0xdd9450: the only call of SDL_GL_SwapWindow: return at once.
    "noswap": ("ff b1 98 00 00 00 ff 15 40 75 f0 00 59 c3", "c3 b1 98 00 00 00 ff 15 40 75 f0 00 59 c3"),
    # 0xddbe2a: application->Draw(graphics): drop its argument instead of calling it.
    "nodraw": ("ff 77 18 8b c8 8b 10 ff 52 10 8b 4f 18", "ff 77 18 8b c8 8b 10 83 c4 04 8b 4f 18"),
}


def patch_exe(exe: bytes, names: Iterable[str]) -> bytes:
    for name in names:
        old, new = (bytes.fromhex(text) for text in PATCHES[name])
        if exe.count(old) != 1:
            raise ValueError(f"Can't apply the {name!r} patch: this noita.exe is a different version")
        exe = exe.replace(old, new)
    return exe
