from noita_rl.spaces import (
    _BODY_PACK,
    _HEAD_PACK,
    AGENT_VERSION,
    ENEMY_SLOTS,
    GOLD_SLOTS,
    ITEM_SLOTS,
    MAP_PATCH,
    MATERIAL_PATCH,
    PACKET_BYTES,
    PROP_SLOTS,
    QUICK_SLOTS,
    RAYS,
    SENSOR_VECTOR_SIZE,
    SHOT_FIELDS,
    SHOT_SLOTS,
    WAND_POWERS,
    WAND_SPELLS,
    FactStatus,
    HeldKind,
    ItemKind,
    Material,
    Objective,
    PropKind,
    Reason,
    Terrain,
    checksum,
    parse_packet,
    sensor_vector,
)


def build_packet_bytes() -> bytes:
    ray_dist = 5120
    materials = tuple(Material.AIR for _ in range(MATERIAL_PATCH * MATERIAL_PATCH))
    head = (
        b"NR",
        AGENT_VERSION,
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
        60000,
        0,
        0,
        10000,
        10000,
        80,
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
    body.extend([255, 255])
    body.extend([6, 1, 0, 0, 0, 0])
    body.extend([int(HeldKind.WAND)] * QUICK_SLOTS)
    body.extend([1] + [0] * (WAND_SPELLS - 1))
    body.extend([0] * ENEMY_SLOTS)
    body.extend([1, 2, 2, 150])
    body.extend([12, 0, 0, 512, 20])
    body.extend([500, 60, 60, 180, 3])
    body.extend([0] * WAND_POWERS * (QUICK_SLOTS - 2))
    body.extend([1, 300, -200, -250, 100, 60, 90, 1])
    body.extend([0] * SHOT_FIELDS * (SHOT_SLOTS - 1))
    body.extend([1, -400, 50, int(ItemKind.WAND), 230, 1200, 10, 5, 300, 8])
    body.extend([0] * (4 + WAND_POWERS) * (ITEM_SLOTS - 1))
    rock = Terrain.TOUGH_SOLID + 10 * 16
    body.extend([rock, 0, Terrain.WATER] + [0] * (MAP_PATCH * MAP_PATCH - 4) + [rock])
    body.extend([0, 11, 0, 0])
    body.extend([12, 800])
    body.extend([4, 0, 10, 0])
    body.extend([int(FactStatus.POISON | FactStatus.FROZEN)])
    body.extend([200, -40, 1])
    body.extend([1, 80, 30, int(PropKind.EXPLOSIVE | PropKind.BURNING)])
    body.extend([0] * 3 * (PROP_SLOTS - 1))
    payload = bytearray(_HEAD_PACK.pack(*head) + _BODY_PACK.pack(*body, 0))
    length = len(payload) - 4
    payload[3:5] = length.to_bytes(2, "little")
    crc = checksum(bytes(payload[:length]))
    payload[-4:] = crc.to_bytes(4, "little")
    if len(payload) != PACKET_BYTES:
        msg = f"packet length {len(payload)}, expected {PACKET_BYTES}"
        raise ValueError(msg)
    return bytes(payload)


_FIXTURE_X = 24.0
_FIXTURE_Y = 6000.0
_FIXTURE_GOAL_DX = 120.0


def self_check() -> list[str]:
    errors: list[str] = []
    data = build_packet_bytes()
    try:
        packet = parse_packet(data)
    except ValueError as exc:
        return [f"parse_packet: {exc}"]
    if packet.x != _FIXTURE_X or packet.y != _FIXTURE_Y:
        errors.append(f"position {packet.x},{packet.y}")
    if not packet.has_goal or packet.goal_dx != _FIXTURE_GOAL_DX:
        errors.append("goal vector")
    vec = sensor_vector(packet)
    if vec.shape[0] != SENSOR_VECTOR_SIZE:
        errors.append(f"sensor_vector len {vec.shape[0]}, expected {SENSOR_VECTOR_SIZE}")
    return errors
