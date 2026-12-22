from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

PATCHES = {
    "nowait": [("66 0f 2f d0 76 67 8b 07", "66 0f 2f d0 eb 67 8b 07")],
    "noswap": [
        ("ff b1 98 00 00 00 ff 15 40 75 f0 00 59 c3", "c3 b1 98 00 00 00 ff 15 40 75 f0 00 59 c3")
    ],
    "nodraw": [
        ("ff 77 18 8b c8 8b 10 ff 52 10 8b 4f 18", "ff 77 18 8b c8 e8 f3 af 12 00 8b 4f 18"),
        (
            (
                "8b e5 5d c3 b9 84 43 20 01 e9 53 5e ef ff 00 00 00 00 00 00 00 00 00 00 00 00 "
                "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00"
            ),
            (
                "8b e5 5d c3 b9 84 43 20 01 e9 53 5e ef ff 00 00 a1 44 85 20 01 a3 48 85 20 01 "
                "a1 50 85 20 01 a3 54 85 20 01 a1 5c 85 20 01 a3 60 85 20 01 c2 04 00"
            ),
        ),
    ],
    "inline": [
        ("80 7f 25 00 74 20 8b 45 0c 8b 48 10", "80 7f 25 00 90 90 8b 45 0c 8b 48 10"),
        (
            ("8d 45 f4 66 c7 43 24 00 00 50 8d 45 ec 89 7b 20 8b 4f 18 50 c7 45 f4 30 c4 84 00"),
            ("66 c7 43 24 00 00 89 7b 20 53 e8 41 02 00 00 59 eb 43 90 50 c7 45 f4 30 c4 84 00"),
        ),
    ],
    "notiles": [
        (
            (
                "55 8b ec 6a ff 68 18 42 e4 00 64 a1 00 00 00 00 50 83 ec 78 a1 00 20 15 01 33 "
                "c5 89 45 ec 53 56 57 50 8d 45 f4 64 a3 00 00 00 00 89 4d"
            ),
            (
                "c2 04 00 03 44 24 60 03 8c 24 90 00 00 00 51 50 8b 4f 20 8b 01 ff 50 0c 89 c1 "
                "e8 61 8c 17 00 8b 08 31 c0 85 c9 74 05 8b 01 ff 50 08 c3"
            ),
        ),
        (
            "0f af ca 03 c8 8b 44 24 24 8b 40 18 8b 04 88 85 c0",
            "e8 73 fd 00 00 eb 08 24 24 8b 40 18 8b 04 88 85 c0",
        ),
        (
            "8b 0f 0f af ca 03 c8 8b 47 18 8b 04 88 eb 2a",
            "03 45 e8 03 55 e4 eb 07 47 18 8b 04 88 eb 2a",
        ),
    ],
    "fastgrid": [
        (
            (
                "55 8b ec 83 ec 10 89 4d f0 8b c2 89 45 f4 53 56 8b 30 8b de 57 8b fe c1 eb 18 "
                "c1 ee 08 c1 ef 10 8b d6 83 e2 01 8b c7 83 e0 01 8a 8a 50 0b fe 00 02 88 50 0b "
                "fe 00 8b c3 83 e0 01 02 88 50 0b fe 00 8b 45 f4 8b 10 8b c2 83 e0 01 02 88 50 "
                "0b fe 00 8b c7 88 4d fc 83 e0 02 8b ce 83 e1 02 8a 89 50 0b fe 00 02 88 50 0b "
                "fe 00 8b c3 83 e0 02 02 88 50 0b fe 00 8b c2 83 e0 02 02 88 50 0b fe 00 8b c7 "
                "88 4d fd 83 e0 04 8b ce 83 e1 04 8a 89 50 0b fe 00 02 88 50 0b fe 00 8b c3 83 "
                "e0 04 02 88 50 0b fe 00 8b c2 83 e0 04 02 88 50 0b fe 00 8b c7 88 4d fe 83"
            ),
            (
                "53 66 0f 6e 02 66 0f 6e 8a 00 02 00 00 66 0f 62 c1 66 0f 6e 8a 00 04 00 00 66 "
                "0f 6e 92 00 06 00 00 66 0f 62 ca 66 0f 6c c1 66 0f 71 f0 02 66 0f d7 c0 f3 0f "
                "b8 d8 31 d2 83 fb 0b f5 11 d2 66 0f fc c0 66 0f d7 c0 f3 0f b8 c0 85 c0 74 05 "
                "ba 02 00 00 00 83 f8 0f f5 11 d2 66 0f fc c0 66 0f d7 c0 f3 0f b8 c0 83 f8 03 "
                "f5 11 d2 66 0f fc c0 66 0f d7 c0 f3 0f b8 c0 83 f8 03 f5 11 d2 66 0f fc c0 66 "
                "0f d7 c0 f3 0f b8 c0 83 f8 03 f5 11 d2 66 0f fc c0 66 0f d7 c0 f3 0f b8 c0 83 "
                "f8 03 f5 11 d2 88 51 0f 0f b7 41 0c 6b c0 1d 29 c1 88 99 00 00 08 00 5b c3"
            ),
        )
    ],
    "light": [
        (
            "8b 0d c0 51 20 01 50 e8 88 a2 15 00 c7 45 fc ff ff ff ff",
            "8b 4d dc e8 9c 3f 05 00 90 90 90 90 c7 45 fc ff ff ff ff",
        ),
        ("50 e8 5b 76 19 00 8b 35 04 74 f0 00", "50 e8 5b 76 19 00 eb 27 04 74 f0 00"),
    ],
    "sqrt": [("55 8b ec 83 e4 f8 f3 0f 5a c0 e8 3b", "f3 0f 51 c0 c3 f8 f3 0f 5a c0 e8 3b")],
    "nosound": [
        ("84 c0 0f 84 15 ff ff ff 68 da 00 00 00", "84 c0 90 e9 15 ff ff ff 68 da 00 00 00")
    ],
    "noprofiler": [
        ("55 8b ec 83 e4 f8 6a ff 68 18 2f e0 00", "c3 8b ec 83 e4 f8 6a ff 68 18 2f e0 00")
    ],
    "noevents": [
        (
            "8d 45 c4 50 ff 15 60 75 f0 00 83 c4 04 85 c0 0f 84 27 04 00 00",
            "e9 37 04 00 00 15 60 75 f0 00 83 c4 04 85 c0 0f 84 27 04 00 00",
        )
    ],
    "particles": [
        (
            "8b c2 c1 e8 1f 40 03 c2 89 44 24 44 8d 64 24 00",
            "8b c2 c1 e8 1f 90 03 c2 89 44 24 44 8d 64 24 00",
        )
    ],
}


def patch_exe(exe: bytes, names: "Iterable[str]") -> bytes:
    for name in names:
        for texts in PATCHES[name]:
            old, new = map(bytes.fromhex, texts)
            if exe.count(old) != 1:
                msg = f"Can't apply the {name!r} patch: this noita.exe is a different version"
                raise ValueError(msg)
            exe = exe.replace(old, new)
    return exe
