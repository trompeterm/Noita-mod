import os
import struct
from pathlib import Path

Value = bool | float | str | None

_KIND_NONE = 0
_KIND_BOOL = 1
_KIND_FLOAT = 2
_KIND_STRING = 3
_FASTLZ_CTRL_LITERAL_MAX = 31
_FASTLZ_CTRL_MATCH_MIN = 32
_FASTLZ_LENGTH_ESCAPE = 6
_FASTLZ_BYTE_FILL = 255
_FASTLZ_LEVEL_MAX = 2
_FASTLZ_LEVEL_MIN = 1


def default_mod_settings_path() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")).parent
    return base / "LocalLow" / "Nolla_Games_Noita" / "save00" / "mod_settings.bin"


def _fastlz_extra_length(level: int, data: bytes, ip: int, length: int) -> tuple[int, int]:
    if length != _FASTLZ_LENGTH_ESCAPE:
        return length, ip
    if level == _FASTLZ_LEVEL_MIN:
        return length + data[ip], ip + 1
    while True:
        code = data[ip]
        ip += 1
        length += code
        if code != _FASTLZ_BYTE_FILL:
            break
    return length, ip


def _fastlz_copy_match(out: bytearray, data: bytes, ip: int, ctrl: int, level: int) -> int:
    length = (ctrl >> 5) - 1
    ofs = (ctrl & _FASTLZ_CTRL_LITERAL_MAX) << 8
    ref = len(out) - ofs - 1
    length, ip = _fastlz_extra_length(level, data, ip, length)
    code = data[ip]
    ip += 1
    ref -= code
    if level == _FASTLZ_LEVEL_MAX and code == _FASTLZ_BYTE_FILL and ofs == 31 << 8:
        ref = len(out) - ((data[ip] << 8) + data[ip + 1]) - 8191 - 1
        ip += 2
    if ref < 0:
        msg = "Corrupt FastLZ stream (reference before start)"
        raise ValueError(msg)
    for i in range(length + 3):
        out.append(out[ref + i])
    return ip


def fastlz_decompress(data: bytes, expected_size: int) -> bytes:
    level = (data[0] >> 5) + 1
    if level not in (_FASTLZ_LEVEL_MIN, _FASTLZ_LEVEL_MAX):
        msg = f"Unsupported FastLZ level {level}"
        raise ValueError(msg)
    out = bytearray()
    ip = 1
    ctrl = data[0] & _FASTLZ_CTRL_LITERAL_MAX
    while True:
        if ctrl >= _FASTLZ_CTRL_MATCH_MIN:
            ip = _fastlz_copy_match(out, data, ip, ctrl, level)
        else:
            out += data[ip : ip + ctrl + 1]
            ip += ctrl + 1
        if ip >= len(data):
            break
        ctrl = data[ip]
        ip += 1
    if len(out) != expected_size:
        msg = f"FastLZ size mismatch: got {len(out)}, expected {expected_size}"
        raise ValueError(msg)
    return bytes(out)


def parse_mod_settings(raw: bytes) -> dict[str, Value]:
    compressed, uncompressed = struct.unpack_from("<II", raw, 0)
    body = raw[8 : 8 + compressed]
    if compressed != uncompressed:
        body = fastlz_decompress(body, uncompressed)
    pos = 0

    def take(n: int) -> bytes:
        nonlocal pos
        if pos + n > len(body):
            msg = "Truncated mod settings file"
            raise ValueError(msg)
        chunk = body[pos : pos + n]
        pos += n
        return chunk

    def value(kind: int) -> Value:
        if kind == _KIND_NONE:
            return None
        if kind == _KIND_BOOL:
            return struct.unpack(">I", take(4))[0] != 0
        if kind == _KIND_FLOAT:
            return struct.unpack(">d", take(8))[0]
        if kind == _KIND_STRING:
            (length,) = struct.unpack(">I", take(4))
            return take(length).decode("utf-8", "replace")
        msg = f"Unknown mod setting value type {kind}"
        raise ValueError(msg)

    (count,) = struct.unpack(">Q", take(8))
    settings: dict[str, Value] = {}
    for _ in range(count):
        (name_len,) = struct.unpack(">I", take(4))
        name = take(name_len).decode("utf-8", "replace")
        current_type, next_type = struct.unpack(">II", take(8))
        settings[name] = value(current_type)
        value(next_type)
    return settings


def read_mod_settings(path: Path | None = None) -> dict[str, Value]:
    return parse_mod_settings((path or default_mod_settings_path()).read_bytes())


def encode_mod_settings(settings: dict[str, Value]) -> bytes:
    def value(v: Value) -> tuple[int, bytes]:
        if v is None:
            return _KIND_NONE, b""
        if isinstance(v, bool):
            return _KIND_BOOL, struct.pack(">I", int(v))
        if isinstance(v, (int, float)):
            return _KIND_FLOAT, struct.pack(">d", float(v))
        data = str(v).encode("utf-8")
        return _KIND_STRING, struct.pack(">I", len(data)) + data

    body = bytearray(struct.pack(">Q", len(settings)))
    for name, v in settings.items():
        encoded = name.encode("utf-8")
        kind, data = value(v)
        body += (
            struct.pack(">I", len(encoded)) + encoded + struct.pack(">II", kind, kind) + data + data
        )
    packed = fastlz_literals(bytes(body))
    return struct.pack("<II", len(packed), len(body)) + packed


_FASTLZ_LITERAL_CHUNK = 32


def fastlz_literals(data: bytes) -> bytes:
    out = bytearray()
    for start in range(0, len(data), _FASTLZ_LITERAL_CHUNK):
        chunk = data[start : start + _FASTLZ_LITERAL_CHUNK]
        out.append(len(chunk) - 1)
        out += chunk
    return bytes(out)


def write_mod_settings(path: Path, settings: dict[str, Value]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode_mod_settings(settings))
