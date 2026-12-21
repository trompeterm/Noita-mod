"""Read Noita's save00/mod_settings.bin, where ModSettingSet() values are persisted.

Layout (worked out from real files; little-endian header, big-endian body):
    u32 compressed_size, u32 uncompressed_size, then the body, FastLZ-compressed
    unless both sizes are equal.
    body: u64 count, then per entry:
        u32 name_len, name, u32 current_type, u32 next_type, current value, next value
    value types: 0 none (no bytes), 1 bool (u32), 2 number (f64), 3 string (u32 len + bytes)
"""

from __future__ import annotations

import os
import struct
from collections.abc import Sequence
from pathlib import Path

Value = bool | float | str | None


def default_mod_settings_path() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")).parent
    return base / "LocalLow" / "Nolla_Games_Noita" / "save00" / "mod_settings.bin"


def fastlz_decompress(data: bytes, expected_size: int) -> bytes:
    # FastLZ picks level 2 for inputs over 64 KiB, e.g. once many rooms are exported.
    level = (data[0] >> 5) + 1
    if level not in (1, 2):
        raise ValueError(f"Unsupported FastLZ level {level}")
    out = bytearray()
    ip = 1
    ctrl = data[0] & 31
    while True:
        if ctrl >= 32:
            length = (ctrl >> 5) - 1
            ofs = (ctrl & 31) << 8
            ref = len(out) - ofs - 1
            if length == 6:
                if level == 1:
                    length += data[ip]
                    ip += 1
                else:
                    while True:
                        code = data[ip]
                        ip += 1
                        length += code
                        if code != 255:
                            break
            code = data[ip]
            ip += 1
            ref -= code
            if level == 2 and code == 255 and ofs == 31 << 8:  # far match: 16-bit distance
                ref = len(out) - ((data[ip] << 8) + data[ip + 1]) - 8191 - 1
                ip += 2
            if ref < 0:
                raise ValueError("Corrupt FastLZ stream (reference before start)")
            for i in range(length + 3):  # byte by byte: matches may overlap
                out.append(out[ref + i])
        else:
            out += data[ip:ip + ctrl + 1]
            ip += ctrl + 1
        if ip >= len(data):
            break
        ctrl = data[ip]
        ip += 1
    if len(out) != expected_size:
        raise ValueError(f"FastLZ size mismatch: got {len(out)}, expected {expected_size}")
    return bytes(out)


def parse_mod_settings(raw: bytes, pairs: bool = False) -> dict[str, Value]:
    """Current value of every setting (the value the running game sees); with pairs,
    (current, next) for each: next is what a new game will use."""
    compressed, uncompressed = struct.unpack_from("<II", raw, 0)
    body = raw[8:8 + compressed]
    if compressed != uncompressed:
        body = fastlz_decompress(body, uncompressed)
    pos = 0

    def take(n: int) -> bytes:
        nonlocal pos
        if pos + n > len(body):
            raise ValueError("Truncated mod settings file")
        chunk = body[pos:pos + n]
        pos += n
        return chunk

    def value(kind: int) -> Value:
        if kind == 0:
            return None
        if kind == 1:
            return struct.unpack(">I", take(4))[0] != 0
        if kind == 2:
            return struct.unpack(">d", take(8))[0]
        if kind == 3:
            (length,) = struct.unpack(">I", take(4))
            return take(length).decode("utf-8", "replace")
        raise ValueError(f"Unknown mod setting value type {kind}")

    (count,) = struct.unpack(">Q", take(8))
    settings: dict[str, Value] = {}
    for _ in range(count):
        (name_len,) = struct.unpack(">I", take(4))
        name = take(name_len).decode("utf-8", "replace")
        current_type, next_type = struct.unpack(">II", take(8))
        current = value(current_type)
        following = value(next_type)
        settings[name] = (current, following) if pairs else current
    return settings


def read_mod_settings(path: Path | None = None) -> dict[str, Value]:
    return parse_mod_settings((path or default_mod_settings_path()).read_bytes())


def update_mod_settings(path: Path, changes: dict[str, Value], remove: Sequence[str] = ()) -> None:
    """Change some settings in an existing mod_settings.bin and keep the rest as they are,
    including values chosen in the menu that only apply from the next new game. Noita
    rewrites this file when it closes: change it while Noita isn't running."""
    settings = parse_mod_settings(path.read_bytes(), pairs=True) if path.exists() else {}
    for name in remove:
        settings.pop(name, None)
    settings.update(changes)
    write_mod_settings(path, settings)


def encode_mod_settings(settings: dict[str, Value]) -> bytes:
    """Build a mod_settings.bin with each value as both the current and the next value.

    The body is stored as FastLZ literal runs (see fastlz_literals).
    Setting both values matters: on a new game, Noita copies a setting's next value
    into its current one (MOD_SETTING_SCOPE_NEW_GAME).
    """

    def value(v: Value) -> tuple[int, bytes]:
        if v is None:
            return 0, b""
        if isinstance(v, bool):
            return 1, struct.pack(">I", int(v))
        if isinstance(v, (int, float)):
            return 2, struct.pack(">d", float(v))
        data = str(v).encode("utf-8")
        return 3, struct.pack(">I", len(data)) + data

    body = bytearray(struct.pack(">Q", len(settings)))
    for name, v in settings.items():
        encoded = name.encode("utf-8")
        current, following = v if isinstance(v, tuple) else (v, v)  # (current, next) from pairs=True
        kind, data = value(current)
        next_kind, next_data = value(following)
        body += struct.pack(">I", len(encoded)) + encoded + struct.pack(">II", kind, next_kind) + data + next_data
    packed = fastlz_literals(bytes(body))
    return struct.pack("<II", len(packed), len(body)) + packed


def fastlz_literals(data: bytes) -> bytes:
    """A valid FastLZ level-1 stream made only of literal runs (no actual compression).

    Noita ignores a mod_settings.bin whose body is stored uncompressed, and a stream of
    literal runs (a control byte n < 32, then n + 1 bytes) is the simplest one it accepts.
    """
    out = bytearray()
    for start in range(0, len(data), 32):
        chunk = data[start:start + 32]
        out.append(len(chunk) - 1)
        out += chunk
    return bytes(out)


def write_mod_settings(path: Path, settings: dict[str, Value]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode_mod_settings(settings))
