from noita_rl.spaces import (
    _BODY_PACK,
    _HEAD_PACK,
    ENEMY_SLOTS,
    GOLD_SLOTS,
    MATERIAL_PATCH,
    PACKET_BYTES,
    RAYS,
    SENSOR_VECTOR_SIZE,
    HeldKind,
    Material,
    Objective,
    Reason,
    checksum,
    parse_packet,
    sensor_vector,
)


def build_packet_bytes() -> bytes:
    ray_dist = 1600
    materials = tuple(Material.AIR for _ in range(MATERIAL_PATCH * MATERIAL_PATCH))
    head = (
        b"NR",
        4,
        0,
        1000,
        1,
        0,
        1,
        1,
        1,
        int(Objective.REACH_GOAL),
        0,
        int(Reason.NONE),
        50,
        1800,
        0,
        0,
        240,
        160,
        0,
        0,
        10000,
        10000,
        0,
        1 | 2,
        0,
        0,
        0,
        100,
        100,
        1200,
        -80,
        1500,
        0,
        0,
        1,
        int(HeldKind.WAND),
        0,
        *materials,
    )
    body: list[int] = []
    for _ in range(ENEMY_SLOTS):
        body.extend([0, 0, 0])
    for _ in range(GOLD_SLOTS):
        body.extend([0, 0])
    body.append(RAYS)
    body.extend([ray_dist] * RAYS * 2)
    payload = bytearray(_HEAD_PACK.pack(*head) + _BODY_PACK.pack(*body, 0))
    length = len(payload) - 4
    payload[3:5] = length.to_bytes(2, "little")
    crc = checksum(bytes(payload[:length]))
    payload[-4:] = crc.to_bytes(4, "little")
    assert len(payload) == PACKET_BYTES
    return bytes(payload)


def self_check() -> list[str]:
    errors: list[str] = []
    data = build_packet_bytes()
    try:
        packet = parse_packet(data)
    except ValueError as exc:
        return [f"parse_packet: {exc}"]
    if packet.x != 24.0 or packet.y != 16.0:
        errors.append(f"position {packet.x},{packet.y}")
    if not packet.has_goal or packet.goal_dx != 120.0:
        errors.append("goal vector")
    vec = sensor_vector(packet)
    if vec.shape[0] != SENSOR_VECTOR_SIZE:
        errors.append(f"sensor_vector len {vec.shape[0]}, expected {SENSOR_VECTOR_SIZE}")
    return errors
