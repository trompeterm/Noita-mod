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
    "inline": [
        ("80 7f 25 00 74 20 8b 45 0c 8b 48 10", "80 7f 25 00 90 90 8b 45 0c 8b 48 10"),
        # 0x84c1e0: the same for a task without a group: call the function that the pool's
        # threads would call (0x84c430), instead of queueing it.
        ("8d 45 f4 66 c7 43 24 00 00 50 8d 45 ec 89 7b 20 8b 4f 18 50 c7 45 f4 30 c4 84 00",
         "66 c7 43 24 00 00 89 7b 20 53 e8 41 02 00 00 59 eb 43 90 50 c7 45 f4 30 c4 84 00"),
    ],
    # 0x47a852: "if FMOD didn't start, release it and play without sound": always. Noita's own
    # path for a PC without audio, so nothing piles up; the mixer thread took 10% of a core.
    "nosound": [("84 c0 0f 84 15 ff ff ff 68 da 00 00 00", "84 c0 90 e9 15 ff ff ff 68 da 00 00 00")],
    # 0x45cd50: the end of a timed section for Noita's own profiler: don't record it. There are
    # hundreds per frame, and in Wine finding out the current thread asks wineserver twice.
    "noprofiler": [("55 8b ec 83 e4 f8 6a ff 68 18 2f e0 00", "c3 8b ec 83 e4 f8 6a ff 68 18 2f e0 00")],
    # 0xddbfb5: ask SDL for window and input events every frame: skip it. The mod writes the
    # controls itself, and nobody sits at this window.
    "noevents": [("8d 45 c4 50 ff 15 60 75 f0 00 83 c4 04 85 c0 0f 84 27 04 00 00",
                  "e9 37 04 00 00 15 60 75 f0 00 83 c4 04 85 c0 0f 84 27 04 00 00")],
    # 0x9a4210: WorldLightAndFogUpdateJob, the light and fog of war on the screen: skip it.
    "nolight": [("8b 49 04 e9 98 1c da ff", "c3 49 04 e9 98 1c da ff")],
}


def patch_exe(exe: bytes, names: Iterable[str]) -> bytes:
    for name in names:
        for texts in PATCHES[name]:
            old, new = map(bytes.fromhex, texts)
            if exe.count(old) != 1:
                raise ValueError(f"Can't apply the {name!r} patch: this noita.exe is a different version")
            exe = exe.replace(old, new)
    return exe
