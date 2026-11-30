from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from noita_rl.contracts import (
    TELEMETRY_CELL_SIZE,
    TELEMETRY_COLS,
    TELEMETRY_ORIGIN_X,
    TELEMETRY_ORIGIN_Y,
    TELEMETRY_ROWS,
)
from noita_rl.telemetry.protocol import TelemetryPacket, unpack_inventory_row, unpack_row0


@dataclass(slots=True)
class DecodedObservation:
    pixels: np.ndarray
    telemetry: TelemetryPacket
    inventory: list


def decode_strip_from_pixels(pixels: np.ndarray) -> list[bytes]:
    rows: list[bytes] = []
    for row in range(TELEMETRY_ROWS):
        row_bytes: list[int] = []
        base_y = TELEMETRY_ORIGIN_Y + row * TELEMETRY_CELL_SIZE
        for col in range(TELEMETRY_COLS):
            base_x = TELEMETRY_ORIGIN_X + col * TELEMETRY_CELL_SIZE
            sample = pixels[base_y : base_y + TELEMETRY_CELL_SIZE, base_x : base_x + TELEMETRY_CELL_SIZE]
            if sample.size == 0:
                row_bytes.append(0)
                continue
            row_bytes.append(int(sample[..., 0].mean()))
        rows.append(bytes(row_bytes))
    return rows


def decode_observation(pixels: np.ndarray) -> DecodedObservation:
    try:
        rows = decode_strip_from_pixels(pixels)
        return _decode_rows(pixels, rows)
    except (ValueError, IndexError):
        rows = _decode_scaled_rows(pixels)
        return _decode_rows(pixels, rows)


def _decode_rows(pixels: np.ndarray, rows: list[bytes]) -> DecodedObservation:
    packet = unpack_row0(rows[0])
    inventory = unpack_inventory_row(rows[1], packet.inventory_slots)
    packet.inventory = inventory
    return DecodedObservation(pixels=pixels, telemetry=packet, inventory=inventory)


def _decode_scaled_rows(pixels: np.ndarray, search: int = 100) -> list[bytes]:
    """Find the grayscale v1 strip when Noita scales GUI coordinates to screen pixels."""

    region = pixels[:search, :search, :3].astype(np.int16)
    mask = (np.abs(region - 78) <= 2).all(axis=2)  # first byte: ASCII "N"
    ys, xs = np.nonzero(mask)
    origins: set[tuple[int, int]] = set()
    for y, x in zip(ys.tolist(), xs.tolist(), strict=True):
        x0, y0 = x, y
        while x0 > 0 and mask[y0, x0 - 1]:
            x0 -= 1
        while y0 > 0 and mask[y0 - 1, x0]:
            y0 -= 1
        origins.add((x0, y0))
    errors = []
    for x0, y0 in sorted(origins, key=lambda point: (point[1], point[0])):
        run_x = 0
        while x0 + run_x < mask.shape[1] and mask[y0, x0 + run_x]:
            run_x += 1
        run_y = 0
        while y0 + run_y < mask.shape[0] and mask[y0 + run_y, x0]:
            run_y += 1
        if max(run_x, run_y) < 2:
            continue
        for pitch in np.arange(max(2.0, max(run_x, run_y) - 1.0), max(run_x, run_y) + 3.0, 0.1):
            for shift in (0.0, -0.5, 0.5):
                rows = []
                for row in range(TELEMETRY_ROWS):
                    values = []
                    for col in range(TELEMETRY_COLS):
                        sx = round(x0 + shift + (col + 0.5) * pitch)
                        sy = round(y0 + shift + (row + 0.5) * pitch)
                        if sx >= pixels.shape[1] or sy >= pixels.shape[0]:
                            values = []
                            break
                        values.append(int(pixels[sy, sx, 0]))
                    if not values:
                        break
                    rows.append(bytes(values))
                if len(rows) != TELEMETRY_ROWS:
                    continue
                try:
                    unpack_row0(rows[0])
                except ValueError as error:
                    errors.append(str(error))
                    continue
                return rows
    detail = errors[-1] if errors else "locator byte not found"
    raise ValueError(f"Scaled telemetry strip did not decode: {detail}")
