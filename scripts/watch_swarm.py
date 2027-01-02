import argparse
import contextlib
import csv
import json
import math
import random
import re
import shlex
import struct
import subprocess
import tempfile
import threading
import time
from array import array
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

if TYPE_CHECKING:
    from collections.abc import Iterator

CHUNK = 4 << 20
POLL_S = 2
NUL_POLLS = 15
TERRAIN_BACK = 2000
ROW = struct.Struct("<IffIHBB")
ROWS_PER_REPLY = 200_000
REQUIRED = ("step", "env", "x", "y")
HOST = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*")
MAP_NAME = re.compile(r"map_(\d+)_(-?\d+)_(-?\d+)\.png")
REMOTE_PATH = re.compile(r"/[A-Za-z0-9_./@+=,-]+")
REMOTE_LOOP = """
f=%s
echo "trace ready"
while read -t 60 -r offset limit; do
  if [ -r "$f" ] && info=$(stat -Lc '%%s %%Y' "$f"); then
    set -- $info
    count=$(($1 - offset))
    [ $count -gt $limit ] && count=$limit
    [ $count -lt 0 ] && count=0
    echo "$1 $(($(date +%%s) - $2)) $count"
    [ $count -gt 0 ] && tail -c +$((offset + 1)) "$f" | head -c $count
  else
    echo "-1 0 0"
  fi
done
"""


class LocalFile:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self, offset: int, limit: int) -> tuple[int, int, bytes]:
        try:
            with self.path.open("rb") as file:
                info = self.path.stat()
                file.seek(offset)
                return info.st_size, int(time.time() - info.st_mtime), file.read(limit)
        except FileNotFoundError:
            return -1, 0, b""

    def close(self) -> None:
        pass


class RemoteFile:
    def __init__(self, host: str, path: str) -> None:
        script = REMOTE_LOOP % shlex.quote(path)
        options = ["BatchMode=yes", "ServerAliveInterval=15"]
        self.command = ["ssh", "-T", "-C", *(f"-o{option}" for option in options)]
        self.command += [host, f"exec bash -c {shlex.quote(script)}"]
        self.process: subprocess.Popen[bytes] | None = None

    def connect(self) -> None:
        self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        while (line := self.process.stdout.readline()) != b"trace ready\n":
            if not line:
                msg = "ssh ended before it connected"
                raise ConnectionError(msg)

    def read(self, offset: int, limit: int) -> tuple[int, int, bytes]:
        try:
            if self.process is None:
                self.connect()
            self.process.stdin.write(f"{offset} {limit}\n".encode())
            self.process.stdin.flush()
            header = self.process.stdout.readline().split()
            size, age, count = (int(value) for value in header)
            data = self.process.stdout.read(count)
        except (OSError, ValueError) as error:
            self.close()
            msg = "The ssh connection failed. Trying again."
            raise ConnectionError(msg) from error
        if len(data) < count:
            self.close()
            msg = "The ssh connection was cut off. Trying again."
            raise ConnectionError(msg)
        return size, age, data

    def close(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.process.wait()
            self.process = None


def world_seed(env: int, attempt: int) -> int:
    rng = random.Random(env)  # noqa: S311
    return [rng.randrange(1, 2**31) for _ in range(attempt)][-1]


class WorldMap:
    def __init__(self, path: Path) -> None:
        name = MAP_NAME.fullmatch(path.name)
        if name is None:
            msg = f"Not a map from noita-rl map (map_<seed>_<left>_<top>.png): {path}"
            raise ValueError(msg)
        self.seed, self.left, self.top = (int(value) for value in name.groups())
        self.png = path.read_bytes()


class Trace:
    def __init__(self, source: LocalFile | RemoteFile, seed: int | None = None) -> None:
        self.source = source
        self.seed = seed
        self.lock = threading.Lock()
        self.text = tempfile.TemporaryFile()
        self.offset = 0
        self.size = 0
        self.age = 0
        self.problem = ""
        self.columns: list[str] = []
        self.index: dict[str, int] = {}
        self.rows = bytearray()
        self.starts = array("Q")
        self.reasons = [""]
        self.envs: dict[int, tuple[int, bool, int]] = {}
        self.worlds: dict[int, tuple[int, bool]] = {}
        self.nul_polls = 0
        self.skipped = 0

    def follow(self) -> None:
        delay = POLL_S
        while True:
            try:
                size, age, data = self.source.read(self.offset, CHUNK)
            except OSError as error:
                self.problem = str(error)
                time.sleep(delay)
                delay = min(60, delay * 2)
                continue
            delay = POLL_S
            self.size, self.age = size, age
            if size < 0:
                self.problem = "There is no readable trace.csv in this run folder yet."
            elif size < self.offset:
                self.problem = "trace.csv got shorter. Restart the viewer."
                return
            else:
                self.problem = ""
            with self.lock:
                taken = self.take(data)
            if self.columns and (missing := set(REQUIRED) - set(self.columns)):
                self.problem = f"trace.csv has no column: {', '.join(sorted(missing))}"
                return
            if not taken or len(data) < CHUNK:
                time.sleep(POLL_S)

    def take(self, data: bytes) -> int:
        nul = data.find(b"\0")
        end = data.rfind(b"\n", 0, nul if nul >= 0 else len(data)) + 1
        if end:
            self.nul_polls = 0
            self.parse(data[:end])
        elif nul >= 0:
            self.nul_polls += 1
            if self.nul_polls > NUL_POLLS:
                end = data.find(b"\n", nul) + 1
                if not end and len(data) >= CHUNK:
                    end = len(data)
                self.skipped += end > 0
        self.text.seek(self.offset)
        self.text.write(data[:end])
        self.offset += end
        return end

    def parse(self, data: bytes) -> None:
        start = following = self.offset

        def lines() -> "Iterator[str]":
            nonlocal start, following
            for line in data.split(b"\n")[:-1]:
                start = following
                following += len(line) + 1
                yield line.decode("utf-8", "replace")

        for fields in csv.reader(lines()):
            if not self.columns:
                self.columns = fields
                self.index = {name: column for column, name in enumerate(fields)}
                if not set(REQUIRED) <= set(fields):
                    return
            elif len(fields) != len(self.columns) or not self.add(fields, start):
                self.skipped += 1

    def add(self, fields: list[str], start: int) -> bool:
        try:
            step, env = (int(fields[self.index[name]]) for name in ("step", "env"))
            x, y = (float(fields[self.index[name]]) for name in ("x", "y"))
            clock = int(fields[self.index["steps"]]) if "steps" in self.index else 0
            attempt, ended, previous = self.envs.get(env, (1, False, 0))
            attempt += ended or clock < previous
            if env not in self.worlds or self.worlds[env][0] != attempt:
                self.worlds[env] = attempt, world_seed(env, attempt) == self.seed
            ended = "terminal" in self.index and fields[self.index["terminal"]] == "True"
            reason = fields[self.index["reason"]] if "reason" in self.index else "ended"
            if ended and reason not in self.reasons:
                self.reasons.append(reason)
            code = self.reasons.index(reason) if ended else 0
            packed = ROW.pack(step, x, y, attempt, env, code, self.worlds[env][1])
        except (ValueError, OverflowError, struct.error):
            return False
        if not (math.isfinite(x) and math.isfinite(y)):
            return False
        self.envs[env] = attempt, ended, clock
        self.rows += packed
        self.starts.append(start)
        return True

    def status(self) -> dict[str, object]:
        return {
            "rows": len(self.starts),
            "read": self.offset,
            "size": self.size,
            "age": self.age,
            "problem": self.problem,
            "skipped": self.skipped,
            "columns": self.columns,
            "reasons": self.reasons,
        }

    def packed_rows(self, first: int) -> bytes:
        with self.lock:
            return bytes(self.rows[first * ROW.size : (first + ROWS_PER_REPLY) * ROW.size])

    def full_row(self, number: int) -> dict[str, str]:
        with self.lock:
            self.text.seek(self.starts[number])
            line = self.text.readline().decode("utf-8", "replace")
        return dict(zip(self.columns, next(csv.reader([line])), strict=True))

    def seen_row(self, number: int) -> dict[str, str]:
        row = self.full_row(number)
        if "terrain" not in row:
            return row
        life = ROW.unpack_from(self.rows, number * ROW.size)[3:5]
        for back in range(number, max(-1, number - TERRAIN_BACK), -1):
            if ROW.unpack_from(self.rows, back * ROW.size)[3:5] == life:
                seen = self.full_row(back)
                if seen["terrain"]:
                    return row | {
                        "terrain": seen["terrain"],
                        "seen_x": seen["x"],
                        "seen_y": seen["y"],
                    }
        return row


def handler_for(trace: Trace, name: str, world: WorldMap | None) -> type[BaseHTTPRequestHandler]:
    page = Path(__file__).with_suffix(".html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            kind = "application/json"
            try:
                if url.path == "/":
                    kind, body = "text/html; charset=utf-8", page
                elif url.path == "/status":
                    place = world and [world.seed, world.left, world.top]
                    body = json.dumps({"run": name, "map": place, **trace.status()}).encode()
                elif url.path == "/map.png" and world is not None:
                    kind, body = "image/png", world.png
                elif url.path == "/rows":
                    kind = "application/octet-stream"
                    body = trace.packed_rows(max(0, int(query["from"][0])))
                elif url.path == "/row":
                    body = json.dumps(trace.seen_row(max(0, int(query["i"][0])))).encode()
                else:
                    self.send_error(404)
                    return
            except (KeyError, ValueError, IndexError):
                self.send_error(400)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with contextlib.suppress(ConnectionError):
                self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    return Handler


def open_source(run: str, host: str | None) -> LocalFile | RemoteFile:
    if host is None:
        folder = Path(run)
        if not folder.is_dir():
            msg = f"Not a folder: {run}"
            raise ValueError(msg)
        return LocalFile(folder / "trace.csv")
    if not HOST.fullmatch(host):
        msg = f"Not a valid ssh host: {host}"
        raise ValueError(msg)
    if not REMOTE_PATH.fullmatch(run):
        msg = (
            f"Not a valid full path on {host}: {run}\n"
            "Git Bash rewrites paths that start with /. Use PowerShell, "
            "or put MSYS_NO_PATHCONV=1 before the command."
        )
        raise ValueError(msg)
    return RemoteFile(host, f"{run.rstrip('/')}/trace.csv")


def self_check() -> None:
    header = b"step,env,x,y,steps,wand_spells,reason,terminal\r\n"
    first = b'0,0,1.5,-79.0,4,"A,B",none,False\r\n'
    death = b"16,0,2.5,600.0,8,,died,True\r\n"
    after = b"32,0,1.5,-79.0,0,,none,False\r\n"
    reset = b"48,0,1.5,-79.0,-1,,none,False\r\n"
    whole = header + first + death + after + reset
    expected = [(0, 1, ""), (16, 1, "died"), (32, 2, ""), (48, 3, "")]

    def rows(trace: Trace) -> list[tuple[int, int, str]]:
        unpacked = ROW.iter_unpack(trace.rows)
        return [(row[0], row[3], trace.reasons[row[5]]) for row in unpacked]

    for size in (1, 7, 64, len(whole)):
        trace = Trace(LocalFile(Path()))
        end = 0
        while trace.offset < len(whole):
            end = min(len(whole), end + size)
            trace.take(whole[trace.offset : end])
        assert rows(trace) == expected
        assert trace.full_row(0)["wand_spells"] == "A,B"
        assert trace.full_row(1)["reason"] == "died"

    trace = Trace(LocalFile(Path()))
    trace.take(b"step,env,x,y,terrain\n0,0,1,2,AA\n1,1,3,4,BB\n2,0,5,6,\n3,1,7,8,CC\n4,2,9,9,\n")
    assert [trace.seen_row(2)[name] for name in ("x", "terrain", "seen_x")] == ["5", "AA", "1"]
    assert not trace.seen_row(4)["terrain"]

    trace = Trace(LocalFile(Path()))
    hole = header + first + b"\0" * len(death) + after + reset
    trace.take(hole)
    assert trace.offset == len(header + first)
    trace.take(hole[trace.offset :])
    trace.take(whole[trace.offset :])
    assert rows(trace) == expected
    assert not trace.skipped

    trace = Trace(LocalFile(Path()))
    for _ in range(NUL_POLLS + 3):
        trace.take(hole[trace.offset :])
    assert trace.skipped == 1
    assert [row[0] for row in rows(trace)] == [0, 48]
    assert trace.full_row(1)["step"] == "48"

    trace = Trace(LocalFile(Path()))
    trace.take(header + b"0,0,nan,1,4,,none,False\r\nbroken\r\n" + first)
    assert len(rows(trace)) == 1
    assert trace.skipped == 2

    trace = Trace(LocalFile(Path()), world_seed(0, 2))
    trace.take(whole)
    assert [row[6] for row in ROW.iter_unpack(trace.rows)] == [0, 0, 1, 0]

    bad = [("/runs/a", "-oProxyCommand=x"), ("/runs/a", "host;id"), ("/runs/a", "")]
    bad += [("/runs/$(id)", "host"), ("/runs/a b", "host"), ("/runs/a\nid", "host")]
    bad += [("C:/Program Files/Git/data", "host"), ("/runs/a'b", "host")]
    for run, host in bad:
        try:
            open_source(run, host)
        except ValueError:
            continue
        msg = f"accepted {run!r} on {host!r}"
        raise AssertionError(msg)
    open_source("/data/runs/20261222-e15_x.1", "user@host.example.edu")
    print("self-check passed")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Show all agents of a training run on one map, live or as a replay."
    )
    parser.add_argument("run", nargs="?", help="run folder that holds trace.csv")
    parser.add_argument("--ssh", metavar="HOST", help="read the folder on this ssh host")
    parser.add_argument(
        "--map", type=Path, help="picture from noita-rl map to draw behind the paths"
    )
    parser.add_argument("--port", type=int, default=0, help="default: any free port")
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        self_check()
        return
    if args.run is None:
        parser.error("give a run folder")
    try:
        source = open_source(args.run, args.ssh)
        world = WorldMap(args.map) if args.map else None
    except (OSError, ValueError) as error:
        parser.error(str(error))
    trace = Trace(source, world.seed if world else None)
    name = Path(args.run).resolve().name if args.ssh is None else args.run.rstrip("/")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(trace, name, world))
    threading.Thread(target=trace.follow, daemon=True).start()
    print(f"Open http://127.0.0.1:{server.server_port} (Ctrl+C stops the viewer)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        source.close()


if __name__ == "__main__":
    main()
