import numpy as np

from noita_rl.contracts import TELEMETRY_COLS, TerminalState
from noita_rl.telemetry.decode import decode_observation
from noita_rl.telemetry.protocol import TelemetryPacket, bytes_to_strip, pack_row0, unpack_row0


def test_row0_roundtrip():
    packet = TelemetryPacket(
        frame=120,
        episode=3,
        player_x=256.9,
        player_y=512.2,
        vel_x=1.25,
        vel_y=-0.5,
        hp=0.75,
        max_hp=1.25,
        gold=150,
        active_slot=2,
        terminal=TerminalState.ACTIVE,
        terminal_reason=0,
        reward=0.125,
        event_flags=3,
        inventory_slots=4,
        inventory=[],
    )
    row = pack_row0(packet)
    decoded = unpack_row0(row)
    assert decoded.frame == packet.frame
    assert decoded.episode == packet.episode
    assert abs(decoded.player_x - packet.player_x) < 1.0
    assert abs(decoded.reward - packet.reward) < 0.01
    assert decoded.inventory_slots == packet.inventory_slots


def test_decoder_locates_gui_scaled_legacy_strip():
    packet = TelemetryPacket(
        frame=321, episode=7, player_x=20, player_y=30, vel_x=0, vel_y=0,
        hp=4, max_hp=4, gold=0, active_slot=0, terminal=TerminalState.SUCCESS,
        terminal_reason=2, reward=1, event_flags=0, inventory_slots=0, inventory=[],
    )
    rows = [pack_row0(packet).ljust(TELEMETRY_COLS, b"\0"), *(b"\0" * TELEMETRY_COLS,) * 3]
    cells = bytes_to_strip(rows)
    scaled = np.repeat(np.repeat(cells, 8, axis=0), 8, axis=1)
    screen = np.zeros((720, 1280, 3), dtype=np.uint8)
    screen[8 : 8 + scaled.shape[0], 8 : 8 + scaled.shape[1]] = scaled
    decoded = decode_observation(screen)
    assert decoded.telemetry.frame == 321
    assert decoded.telemetry.terminal == TerminalState.SUCCESS
