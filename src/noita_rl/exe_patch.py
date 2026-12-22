"""Small patches to a private copy of noita.exe, for training faster than real time.

Noita's main loop (0xddb860) runs one fixed 1/60 s update per frame, draws, shows the frame,
then waits until 1/60 s of real time has passed. The update's time step comes from the
framerate setting, not from the clock, so without the wait the same frames just come sooner.
(Raising the framerate setting instead shrinks the time step and changes the game.)
"""

from __future__ import annotations

from collections.abc import Iterable

# name: [(bytes around the patch, which must occur exactly once; what replaces them), ...]
PATCHES = {
    # 0xddb9cd: "if the frame took less than 1/60 s, wait": never wait.
    "nowait": [("66 0f 2f d0 76 67 8b 07", "66 0f 2f d0 eb 67 8b 07")],
    # 0xdd9450: the only call of SDL_GL_SwapWindow: return at once.
    "noswap": [("ff b1 98 00 00 00 ff 15 40 75 f0 00 59 c3", "c3 b1 98 00 00 00 ff 15 40 75 f0 00 59 c3")],
    # 0xddbe2a: application->Draw(graphics): only empty the three lists of things to draw, as
    # Noita does when it draws (0x8279ed). Left alone they grow by 11 KB per frame, and the
    # 32-bit game runs out of memory after about 46,000 frames.
    "nodraw": [
        ("ff 77 18 8b c8 8b 10 ff 52 10 8b 4f 18", "ff 77 18 8b c8 e8 f3 af 12 00 8b 4f 18"),
        # In the unused end of the code section (0xf06e20): for each list, end = begin.
        ("8b e5 5d c3 b9 84 43 20 01 e9 53 5e ef ff 00 00" + " 00" * 33,
         "8b e5 5d c3 b9 84 43 20 01 e9 53 5e ef ff 00 00 a1 44 85 20 01 a3 48 85 20 01 "
         "a1 50 85 20 01 a3 54 85 20 01 a1 5c 85 20 01 a3 60 85 20 01 c2 04 00"),
    ],
    # 0x84c255: give a task to the thread pool, unless its group says to run it at once: always
    # run it at once. The main thread only spins until such tasks are done, and on a single core
    # (envs.pin_to_core) that spinning takes time from the threads it waits for.
    "inline": [("80 7f 25 00 74 20 8b 45 0c 8b 48 10", "80 7f 25 00 90 90 8b 45 0c 8b 48 10")],
    # 0x723650: GridWorld::RenderTiles: colour the visible cells for the picture: return at once.
    "notiles": [
        ("55 8b ec 6a ff 68 18 42 e4 00", "c2 04 00 6a ff 68 18 42 e4 00"),
        # 0x71258b: a few particles look for obstacles in the list of visible cells that RenderTiles
        # fills: let them look in the world (0x71259a), as all the others do.
        ("8b 0f 0f af ca 03 c8 8b 47 18 8b 04 88 eb 2a", "03 45 e8 03 55 e4 eb 07 47 18 8b 04 88 eb 2a"),
    ],
    # 0x6f1f0c: hand the light and fog update to a thread, then (0x6f2185) spin until it is done:
    # do it here instead, like "inline".
    "light": [
        ("8b 0d c0 51 20 01 50 e8 88 a2 15 00 c7 45 fc ff ff ff ff", "8b 4d dc e8 9c 3f 05 00 90 90 90 90 c7 45 fc ff ff ff ff"),
        ("50 e8 5b 76 19 00 8b 35 04 74 f0 00", "50 e8 5b 76 19 00 eb 27 04 74 f0 00"),
    ],
    # 0x44a410: square root of a float, by way of a double and a DLL: one instruction, same result.
    "sqrt": [("55 8b ec 83 e4 f8 f3 0f 5a c0 e8 3b", "f3 0f 51 c0 c3 f8 f3 0f 5a c0 e8 3b")],
}


def patch_exe(exe: bytes, names: Iterable[str]) -> bytes:
    for name in names:
        for texts in PATCHES[name]:
            old, new = map(bytes.fromhex, texts)
            if exe.count(old) != 1:
                raise ValueError(f"Can't apply the {name!r} patch: this noita.exe is a different version")
            exe = exe.replace(old, new)
    return exe
