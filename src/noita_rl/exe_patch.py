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
        # 0x84c1e0: the same for a task without a group: call what the pool's threads would call
        # (0x84c430). Nobody waits for these, and without real time between frames they ran into
        # the next frame's work: overwritten memory, up to 12 crashes per 100,000 frames.
        ("8d 45 f4 66 c7 43 24 00 00 50 8d 45 ec 89 7b 20 8b 4f 18 50 c7 45 f4 30 c4 84 00",
         "66 c7 43 24 00 00 89 7b 20 53 e8 41 02 00 00 59 eb 43 90 50 c7 45 f4 30 c4 84 00"),
    ],
    # 0x723650: GridWorld::RenderTiles: colour the visible cells for the picture: return at once.
    # Two kinds of particles look for obstacles in the list of visible cells it fills: let them look
    # in the world instead. (Burning cells also drew random numbers here, now they don't.)
    "notiles": [
        # The rest of the function is unused now: the material at screen position eax, ecx.
        ("55 8b ec 6a ff 68 18 42 e4 00 64 a1 00 00 00 00 50 83 ec 78 a1 00 20 15 01 33 c5 89 45 ec 53 56 "
         "57 50 8d 45 f4 64 a3 00 00 00 00 89 4d",
         "c2 04 00 03 44 24 60 03 8c 24 90 00 00 00 51 50 8b 4f 20 8b 01 ff 50 0c 89 c1 e8 61 8c 17 00 8b "
         "08 31 c0 85 c9 74 05 8b 01 ff 50 08 c3"),
        # 0x7138db: specks that drift until they touch something: use that.
        ("0f af ca 03 c8 8b 44 24 24 8b 40 18 8b 04 88 85 c0",
         "e8 73 fd 00 00 eb 08 24 24 8b 40 18 8b 04 88 85 c0"),
        # 0x71258b: particles that stay on the screen: go on where all the others look (0x71259a).
        ("8b 0f 0f af ca 03 c8 8b 47 18 8b 04 88 eb 2a", "03 45 e8 03 55 e4 eb 07 47 18 8b 04 88 eb 2a"),
    ],
    # 0x864060: sum up a block of 4x4 cells for the enemies' path finding, 16 cells x 6 flags one by
    # one: count each flag in all 16 cells at once. Same results (SSE2 and popcnt).
    "fastgrid": [("55 8b ec 83 ec 10 89 4d f0 8b c2 89 45 f4 53 56 8b 30 8b de 57 8b fe c1 eb 18 c1 ee 08 c1 ef 10 "
                  "8b d6 83 e2 01 8b c7 83 e0 01 8a 8a 50 0b fe 00 02 88 50 0b fe 00 8b c3 83 e0 01 02 88 50 0b fe "
                  "00 8b 45 f4 8b 10 8b c2 83 e0 01 02 88 50 0b fe 00 8b c7 88 4d fc 83 e0 02 8b ce 83 e1 02 8a 89 "
                  "50 0b fe 00 02 88 50 0b fe 00 8b c3 83 e0 02 02 88 50 0b fe 00 8b c2 83 e0 02 02 88 50 0b fe 00 "
                  "8b c7 88 4d fd 83 e0 04 8b ce 83 e1 04 8a 89 50 0b fe 00 02 88 50 0b fe 00 8b c3 83 e0 04 02 88 "
                  "50 0b fe 00 8b c2 83 e0 04 02 88 50 0b fe 00 8b c7 88 4d fe 83",
                  "53 66 0f 6e 02 66 0f 6e 8a 00 02 00 00 66 0f 62 c1 66 0f 6e 8a 00 04 00 00 66 0f 6e 92 00 06 00 "
                  "00 66 0f 62 ca 66 0f 6c c1 66 0f 71 f0 02 66 0f d7 c0 f3 0f b8 d8 31 d2 83 fb 0b f5 11 d2 66 0f "
                  "fc c0 66 0f d7 c0 f3 0f b8 c0 85 c0 74 05 ba 02 00 00 00 83 f8 0f f5 11 d2 66 0f fc c0 66 0f d7 "
                  "c0 f3 0f b8 c0 83 f8 03 f5 11 d2 66 0f fc c0 66 0f d7 c0 f3 0f b8 c0 83 f8 03 f5 11 d2 66 0f fc "
                  "c0 66 0f d7 c0 f3 0f b8 c0 83 f8 03 f5 11 d2 66 0f fc c0 66 0f d7 c0 f3 0f b8 c0 83 f8 03 f5 11 "
                  "d2 88 51 0f 0f b7 41 0c 6b c0 1d 29 c1 88 99 00 00 08 00 5b c3")],
    # 0x6f1f0c: hand the light and fog update to a thread, then (0x6f2185) spin until it is done:
    # do it here instead, like "inline".
    "light": [
        ("8b 0d c0 51 20 01 50 e8 88 a2 15 00 c7 45 fc ff ff ff ff", "8b 4d dc e8 9c 3f 05 00 90 90 90 90 c7 45 fc ff ff ff ff"),
        ("50 e8 5b 76 19 00 8b 35 04 74 f0 00", "50 e8 5b 76 19 00 eb 27 04 74 f0 00"),
    ],
    # 0x44a410: square root of a float, by way of a double and a DLL: one instruction, same result.
    "sqrt": [("55 8b ec 83 e4 f8 f3 0f 5a c0 e8 3b", "f3 0f 51 c0 c3 f8 f3 0f 5a c0 e8 3b")],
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
}


def patch_exe(exe: bytes, names: Iterable[str]) -> bytes:
    for name in names:
        for texts in PATCHES[name]:
            old, new = map(bytes.fromhex, texts)
            if exe.count(old) != 1:
                raise ValueError(f"Can't apply the {name!r} patch: this noita.exe is a different version")
            exe = exe.replace(old, new)
    return exe
