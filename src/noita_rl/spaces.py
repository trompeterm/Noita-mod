import struct
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import NamedTuple

import numpy as np

AGENT_VERSION = 17
RAYS = 16
ENEMY_SLOTS = 8
GOLD_SLOTS = 4
SHOT_SLOTS = 6
SHOT_SPEED = 500.0
SHOT_FIELDS = 7
MAX_FUSE = 255
ITEM_SLOTS = 6
ITEM_PRICE = 500
BIOMES = 13
QUICK_SLOTS = 4
WAND_SPELLS = 6
WAND_POWERS = 5
MAX_CASTS = 20
RAY_RANGE = 512.0
MINES_DOOR_X = 885
TARGET_RANGE = 160.0
MATERIAL_PATCH = 5
MAP_PATCH = 32
MAX_DURABILITY = 14
PROP_SLOTS = 8
PROP_FEATURES = 5
PORTAL_FEATURES = 3
FACT_STATUSES = 6
FLASK_CAP = 1000
MAX_WAIT = 255
SIGHT_RANGE = 256.0
LOCATOR = (78, 82, AGENT_VERSION)

_HEAD = "<2sBHIIBBBHBBBIIiiiihhHHIBIhhHHhhHBBBBH25B"
_BODY = (
    "hhH" * ENEMY_SLOTS
    + "hh" * GOLD_SLOTS
    + "B"
    + "H" * RAYS * 2
    + "2B3BHHB"
    + "4B"
    + f"{'H' * WAND_SPELLS}"
    + f"{'B' * ENEMY_SLOTS}"
    + "2B2H"
    + "HBBHB" * QUICK_SLOTS
    + "B"
    + "4h3B" * SHOT_SLOTS
    + "B"
    + "hhBHHBBHB" * ITEM_SLOTS
    + "B" * (MAP_PATCH * MAP_PATCH)
    + "B" * QUICK_SLOTS
    + "HH"
    + "B" * QUICK_SLOTS
    + "B"
    + "hhB"
    + "B"
    + "hhB" * PROP_SLOTS
)


class Button(StrEnum):
    left = "left"
    right = "right"
    up = "up"
    down = "down"
    jump = "jump"
    fire = "fire"
    kick = "kick"
    interact = "interact"
    aim_left = "aim_left"
    aim_right = "aim_right"
    aim_up = "aim_up"
    aim_down = "aim_down"
    spray = "spray"
    throw = "throw"
    slot_1 = "slot_1"
    slot_2 = "slot_2"
    slot_3 = "slot_3"
    slot_4 = "slot_4"
    load = "load"


BUTTONS = tuple(Button)


class Material(IntEnum):
    AIR = 1
    ROCK = 2
    WOOD = 3
    STEEL = 4
    WATER = 5
    LAVA = 6
    SNOW = 7
    GOLD = 8


class Terrain(IntEnum):
    UNSEEN = 0
    AIR = 1
    FIRE = 2
    GAS = 3
    WATER = 4
    LIQUID = 5
    OIL = 6
    HARM = 7
    BURNING_LIQUID = 8
    SOLID = 9
    FLAMMABLE_SOLID = 10
    BURNING_SOLID = 11
    TOUGH_SOLID = 12
    TOUGH_FLAMMABLE_SOLID = 13
    TOUGH_BURNING_SOLID = 14


class HeldKind(IntEnum):
    EMPTY = 0
    WAND = 1
    FLASK = 2
    OTHER = 3


ENEMY_IN_SIGHT = 4
ENEMY_FEATURES = 5
SHOT_FEATURES = 8


class EnemyKind(IntEnum):
    NONE = 0
    MELEE = 1
    RANGED = 2


class ItemKind(IntEnum):
    WAND = 0
    FLASK = 1
    PERK = 2
    SPELL = 3
    HEAL = 4
    OTHER = 5


ITEM_FEATURES = 5 + len(ItemKind) + WAND_POWERS


class Stain(IntEnum):
    NONE = 0
    WET = 1
    OIL = 2
    TOXIC = 4
    FIRE = 8


class FactStatus(IntEnum):
    POISON = 1
    SLIME = 2
    POLYMORPH = 4
    STUN = 8
    FROZEN = 16
    PROTECTION = 32


class PropKind(IntEnum):
    NONE = 0
    EXPLOSIVE = 1
    BURNING = 2


def checksum(payload: bytes) -> int:
    value = 0
    for offset in range(0, len(payload), 4):
        value ^= int.from_bytes(payload[offset : offset + 4].ljust(4, b"\x00"), "little")
    return value & 0xFFFFFFFF


_HEAD_PACK = struct.Struct(_HEAD)
_BODY_PACK = struct.Struct("<" + _BODY + "I")
PACKET_BYTES = _HEAD_PACK.size + _BODY_PACK.size
_SHOTS_AT = QUICK_SLOTS * WAND_POWERS
_ITEMS_AT = _SHOTS_AT + 1 + SHOT_FIELDS * SHOT_SLOTS
_MAP_AT = _ITEMS_AT + 1 + (4 + WAND_POWERS) * ITEM_SLOTS
_DURABILITY_AT = _MAP_AT + MAP_PATCH * MAP_PATCH
_FACTS_AT = _DURABILITY_AT + QUICK_SLOTS


class Objective(IntEnum):
    REACH_GOAL = 1
    KILL_ALL = 2
    COLLECT_GOLD = 3
    SURVIVE = 4


class Reason(IntEnum):
    NONE = 0
    SUCCESS = 1
    DIED = 2
    LEFT_ROOM = 3
    TIMEOUT = 4
    WON = 5


@dataclass(slots=True)
class Target:
    dx: float
    dy: float
    hp: float = 0.0


@dataclass(slots=True)
class Shot:
    dx: float
    dy: float
    vx: float
    vy: float
    blast: int = 0
    fuse: int = 0
    own: int = 0


@dataclass(slots=True)
class Item:
    dx: float
    dy: float
    kind: ItemKind
    price: int
    powers: tuple[float, ...]


@dataclass(slots=True)
class Prop:
    dx: float
    dy: float
    kind: int


@dataclass(slots=True)
class AgentPacket:
    frame: int
    episode: int
    cmd_seq: int
    room_index: int
    room_count: int
    attempt: int
    objective: Objective
    terminal: bool
    reason: Reason
    steps: int
    max_steps: int
    reward: float
    episode_return: float
    x: float
    y: float
    vx: float
    vy: float
    hp: float
    max_hp: float
    gold: int
    on_ground: bool
    has_goal: bool
    in_goal: bool
    overlay: bool
    buttons: frozenset[str]
    aim_x: float
    aim_y: float
    mana: int
    mana_max: int
    goal_dx: float
    goal_dy: float
    goal_dist: float
    enemies_alive: int
    gold_left: int
    held_slot: int
    held_kind: HeldKind
    stains: int
    materials: tuple[int, ...]
    enemies: list[Target] = field(default_factory=list)
    golds: list[Target] = field(default_factory=list)
    rays: list[float] = field(default_factory=list)
    liquid_rays: list[float] = field(default_factory=list)
    air: float = 1.0
    flight: float = 1.0
    echo_aim_bin: int = 0
    echo_aim_r: int = 0
    in_workshop: bool = False
    depth: int = 0
    biome_id: int = 0
    shop_legal: int = 0
    quick_kinds: tuple[int, ...] = field(default_factory=tuple)
    wand_spells: tuple[int, ...] = field(default_factory=tuple)
    enemy_kinds: tuple[int, ...] = field(default_factory=tuple)
    bag: int = 0
    free_slots: int = 0
    own_kills: int = 0
    own_damage: float = 0.0
    wands: tuple[tuple[float, ...], ...] = field(default_factory=tuple)
    shots: list[Shot] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    terrain: tuple[int, ...] = field(default_factory=tuple)
    durability: tuple[int, ...] = field(default_factory=tuple)
    flask_material: int = 0
    flask_fill: int = 0
    wand_wait: tuple[int, ...] = field(default_factory=tuple)
    statuses: int = 0
    portal: Target | None = None
    props: list[Prop] = field(default_factory=list)


def _buttons_from_mask(mask: int) -> frozenset[str]:
    return frozenset(BUTTONS[i].value for i in range(len(BUTTONS)) if mask >> i & 1)


def _wands(powers: list[float]) -> tuple[tuple[float, ...], ...]:
    return tuple(
        (powers[k] / 100, *powers[k + 1 : k + WAND_POWERS])
        for k in range(0, len(powers), WAND_POWERS)
    )


def _items(values: list[int]) -> list[Item]:
    count, *parts = values
    size = 4 + WAND_POWERS
    return [
        Item(parts[k] / 10, parts[k + 1] / 10, ItemKind(parts[k + 2]), parts[k + 3], powers)
        for k in range(0, size * count, size)
        for powers in _wands(parts[k + 4 : k + size])
    ]


def _shots(values: list[int]) -> list[Shot]:
    count, *moves = values
    return [
        Shot(moves[k] / 10, moves[k + 1] / 10, *moves[k + 2 : k + SHOT_FIELDS])
        for k in range(0, SHOT_FIELDS * count, SHOT_FIELDS)
    ]


def parse_packet(data: bytes) -> AgentPacket:
    if len(data) < PACKET_BYTES:
        msg = f"Agent packet too short: {len(data)} < {PACKET_BYTES}"
        raise ValueError(msg)
    if tuple(data[:3]) != LOCATOR:
        msg = "Not an agent packet (bad magic or version)"
        raise ValueError(msg)
    length = int.from_bytes(data[3:5], "little")
    if length != PACKET_BYTES - 4:
        msg = f"Agent packet length {length} != {PACKET_BYTES - 4}: mod and Python out of sync"
        raise ValueError(msg)
    head = _HEAD_PACK.unpack(data[: _HEAD_PACK.size])
    body = _BODY_PACK.unpack(data[_HEAD_PACK.size : PACKET_BYTES])
    if checksum(data[:length]) != body[-1]:
        msg = "Agent packet checksum mismatch"
        raise ValueError(msg)
    (
        _,
        _,
        _,
        frame,
        episode,
        cmd_seq,
        room_index,
        room_count,
        attempt,
        objective,
        terminal,
        reason,
        steps,
        max_steps,
        reward,
        ret,
        x,
        y,
        vx,
        vy,
        hp,
        max_hp,
        gold,
        flags,
        buttons,
        aim_x,
        aim_y,
        mana,
        mana_max,
        goal_dx,
        goal_dy,
        goal_dist,
        enemies_alive,
        gold_left,
        held_slot,
        held_kind,
        stains,
        *materials,
    ) = head
    v = body
    i = 0
    enemies = []
    body_values = v[:-1]
    for _ in range(ENEMY_SLOTS):
        dx, dy, ehp = body_values[i : i + 3]
        i += 3
        if len(enemies) < enemies_alive:
            enemies.append(Target(dx / 10, dy / 10, ehp / 100))
    golds = []
    for _ in range(GOLD_SLOTS):
        dx, dy = body_values[i : i + 2]
        i += 2
        if len(golds) < gold_left:
            golds.append(Target(dx / 10, dy / 10))
    ray_count = body_values[i]
    i += 1
    rays = [d / 10 for d in body_values[i : i + ray_count]]
    liquid = [d / 10 for d in body_values[i + ray_count : i + 2 * ray_count]]
    i += 2 * ray_count
    air, flight = (v / 255 for v in body_values[i : i + 2])
    i += 2
    echo_aim_bin = int(body_values[i])
    echo_aim_r = int(body_values[i + 1])
    meta = int(body_values[i + 2])
    depth = int(body_values[i + 3])
    biome_id = int(body_values[i + 4])
    shop_legal = int(body_values[i + 5])
    i += 6
    quick_kinds = tuple(int(v) for v in body_values[i : i + QUICK_SLOTS])
    i += QUICK_SLOTS
    wand_spells = tuple(int(v) for v in body_values[i : i + WAND_SPELLS])
    i += WAND_SPELLS
    enemy_kinds = tuple(int(v) for v in body_values[i : i + ENEMY_SLOTS])
    bag, free_slots, own_kills, own_damage, *rest = body_values[i + ENEMY_SLOTS :]
    body_facts = _fact_fields(list(rest[_FACTS_AT:]))
    return AgentPacket(
        frame=frame,
        episode=episode,
        cmd_seq=cmd_seq,
        room_index=room_index,
        room_count=room_count,
        attempt=attempt,
        objective=Objective(objective),
        terminal=bool(terminal),
        reason=Reason(reason),
        steps=steps,
        max_steps=max_steps,
        reward=reward / 1000,
        episode_return=ret / 1000,
        x=x / 10,
        y=y / 10,
        vx=vx / 10,
        vy=vy / 10,
        hp=hp / 100,
        max_hp=max_hp / 100,
        gold=gold,
        on_ground=bool(flags & 1),
        has_goal=bool(flags & 2),
        in_goal=bool(flags & 4),
        overlay=bool(flags & 8),
        buttons=_buttons_from_mask(buttons),
        aim_x=aim_x / 1000,
        aim_y=aim_y / 1000,
        mana=mana,
        mana_max=mana_max,
        goal_dx=goal_dx / 10,
        goal_dy=goal_dy / 10,
        goal_dist=goal_dist / 10,
        enemies_alive=enemies_alive,
        gold_left=gold_left,
        held_slot=held_slot,
        held_kind=HeldKind(held_kind),
        stains=stains,
        materials=tuple(int(m) for m in materials),
        enemies=enemies,
        golds=golds,
        rays=rays,
        liquid_rays=liquid,
        air=air,
        flight=flight,
        echo_aim_bin=echo_aim_bin,
        echo_aim_r=echo_aim_r,
        in_workshop=bool(meta & 1),
        depth=depth,
        biome_id=biome_id,
        shop_legal=shop_legal,
        quick_kinds=quick_kinds,
        wand_spells=wand_spells,
        enemy_kinds=enemy_kinds,
        bag=bag,
        free_slots=free_slots,
        own_kills=own_kills,
        own_damage=own_damage / 100,
        wands=_wands(rest[:_SHOTS_AT]),
        shots=_shots(rest[_SHOTS_AT:_ITEMS_AT]),
        items=_items(rest[_ITEMS_AT:_MAP_AT]),
        terrain=tuple(rest[_MAP_AT:_DURABILITY_AT]),
        durability=tuple(rest[_DURABILITY_AT:_FACTS_AT]),
        flask_material=body_facts.flask_material,
        flask_fill=body_facts.flask_fill,
        wand_wait=body_facts.wand_wait,
        statuses=body_facts.statuses,
        portal=body_facts.portal,
        props=body_facts.props,
    )


class _Facts(NamedTuple):
    flask_material: int
    flask_fill: int
    wand_wait: tuple[int, ...]
    statuses: int
    portal: Target | None
    props: list[Prop]


def _fact_fields(facts: list[int]) -> _Facts:
    dx, dy, present = facts[3 + QUICK_SLOTS : 6 + QUICK_SLOTS]
    count, *values = facts[6 + QUICK_SLOTS :]
    return _Facts(
        int(facts[0]),
        int(facts[1]),
        tuple(int(v) for v in facts[2 : 2 + QUICK_SLOTS]),
        int(facts[2 + QUICK_SLOTS]),
        Target(dx / 10, dy / 10) if present else None,
        [Prop(values[k] / 10, values[k + 1] / 10, values[k + 2]) for k in range(0, 3 * count, 3)],
    )


def packet_legend() -> dict[str, object]:
    return {
        "kind": "legend",
        "packet_version": AGENT_VERSION,
        "packet_bytes": PACKET_BYTES,
        "sensor_dim": SENSOR_VECTOR_SIZE,
        "buttons": [b.value for b in BUTTONS],
        "materials": {m.name: int(m) for m in Material},
        "terrain": {t.name: int(t) for t in Terrain},
        "held_kinds": {k.name: int(k) for k in HeldKind},
        "stains": {s.name: int(s) for s in Stain if s != Stain.NONE},
        "statuses": {s.name: int(s) for s in FactStatus},
        "prop_kinds": {k.name: int(k) for k in PropKind if k != PropKind.NONE},
        "objectives": [o.name for o in Objective],
        "reasons": [r.name for r in Reason],
    }


BODY_SIZE = 16
STAIN_SIZE = 4
MATERIAL_SIZE = MATERIAL_PATCH * MATERIAL_PATCH
META_SIZE = 6 + BIOMES
IN_WORKSHOP_INDEX = BODY_SIZE + STAIN_SIZE + MATERIAL_SIZE
DEPTH_INDEX = IN_WORKSHOP_INDEX + 1
PREFIX_SIZE = IN_WORKSHOP_INDEX + META_SIZE + QUICK_SLOTS * (1 + WAND_POWERS)
ENEMY_START = PREFIX_SIZE
GOLD_START = ENEMY_START + ENEMY_FEATURES * ENEMY_SLOTS
SHOT_START = GOLD_START + 3 * GOLD_SLOTS
ITEM_START = SHOT_START + SHOT_FEATURES * SHOT_SLOTS
RAY_START = ITEM_START + ITEM_FEATURES * ITEM_SLOTS
LIQUID_START = RAY_START + RAYS
MEMORY_START = LIQUID_START + RAYS
VISIT_CELL = 64
VISIT_PATCH = 5
MEMORY_SIZE = VISIT_PATCH * VISIT_PATCH + 1
MAP_START = MEMORY_START + MEMORY_SIZE
MAP_END = MAP_START + MAP_PATCH * MAP_PATCH
FACTS_START = MAP_END + QUICK_SLOTS
FACTS_SIZE = 3 + 2 + QUICK_SLOTS + FACT_STATUSES + PORTAL_FEATURES + PROP_FEATURES * PROP_SLOTS
SENSOR_VECTOR_SIZE = FACTS_START + FACTS_SIZE


def _power_values(powers: tuple[float, ...]) -> list[float]:
    damage, blast, dig, reach, casts = powers
    return [
        min(damage, 2.0) / 2,
        min(blast, 64) / 64,
        min(dig, 32) / 32,
        reach / RAY_RANGE,
        casts / MAX_CASTS,
    ]


def sensor_vector(packet: AgentPacket) -> np.ndarray:
    scale = TARGET_RANGE
    values = [
        packet.vx / 200,
        packet.vy / 200,
        packet.hp / max(packet.max_hp, 0.01),
        float(packet.on_ground),
        packet.mana / max(packet.mana_max, 1),
        1 - packet.steps / max(packet.max_steps, 1),
        packet.enemies_alive / ENEMY_SLOTS,
        packet.gold_left / GOLD_SLOTS,
        packet.aim_x,
        packet.aim_y,
        packet.held_slot / 4.0,
        float(packet.held_kind) / float(HeldKind.OTHER),
        packet.air,
        packet.flight,
        packet.y / 512,
        (packet.x - MINES_DOOR_X) / 512,
    ]
    values.extend(
        float(packet.stains & bit != 0) for bit in (Stain.WET, Stain.OIL, Stain.TOXIC, Stain.FIRE)
    )
    values += [m / float(Material.GOLD) for m in packet.materials]
    values += [
        float(packet.in_workshop),
        packet.depth / 64.0,
        *(float(packet.biome_id == biome) for biome in range(BIOMES)),
        packet.echo_aim_bin / 24.0,
        packet.echo_aim_r / 2.0,
        min(packet.bag, QUICK_SLOTS) / QUICK_SLOTS,
        min(packet.free_slots, QUICK_SLOTS) / QUICK_SLOTS,
    ]
    for kind in packet.quick_kinds[:QUICK_SLOTS]:
        values.append(kind / float(HeldKind.OTHER))
    for _ in range(max(0, QUICK_SLOTS - len(packet.quick_kinds))):
        values.append(0.0)
    for powers in packet.wands:
        values += _power_values(powers)
    for slot in range(ENEMY_SLOTS):
        e = packet.enemies[slot] if slot < len(packet.enemies) else None
        kind = packet.enemy_kinds[slot] if slot < len(packet.enemy_kinds) else 0
        if e:
            ranged = kind % ENEMY_IN_SIGHT == EnemyKind.RANGED
            values += [e.dx / scale, e.dy / scale, e.hp, ranged, kind >= ENEMY_IN_SIGHT]
        else:
            values += [0.0] * ENEMY_FEATURES
    for slot in range(GOLD_SLOTS):
        g = packet.golds[slot] if slot < len(packet.golds) else None
        values += [g.dx / scale, g.dy / scale, 1.0] if g else [0.0, 0.0, 0.0]
    for shot in packet.shots:
        speeds = (max(-2.0, min(v / SHOT_SPEED, 2.0)) for v in (shot.vx, shot.vy))
        values += [shot.dx / scale, shot.dy / scale, 1.0, *speeds, min(shot.blast, 64) / 64]
        values += [shot.fuse / MAX_FUSE, float(shot.own)]
    values += [0.0] * SHOT_FEATURES * (SHOT_SLOTS - len(packet.shots))
    for item in packet.items:
        values += [item.dx / scale, item.dy / scale, 1.0]
        values += [min(item.price / ITEM_PRICE, 2.0), float(packet.gold >= item.price)]
        values += [float(item.kind == kind) for kind in ItemKind]
        values += _power_values(item.powers)
    values += [0.0] * ITEM_FEATURES * (ITEM_SLOTS - len(packet.items))
    values += [(d / RAY_RANGE) ** 0.5 for d in packet.rays]
    values += [(d / RAY_RANGE) ** 0.5 for d in packet.liquid_rays]
    values += [0.0] * MEMORY_SIZE
    values += packet.terrain
    values += [d / MAX_DURABILITY for d in packet.durability]
    values += _fact_values(packet)
    return np.asarray(values, dtype=np.float32)


def _fact_values(packet: AgentPacket) -> list[float]:
    values = [
        min(packet.gold / ITEM_PRICE, 4.0),
        packet.hp / 10,
        packet.max_hp / 10,
        packet.flask_material / 512,
        packet.flask_fill / FLASK_CAP,
    ]
    waits = packet.wand_wait[:QUICK_SLOTS]
    values += [wait / MAX_WAIT for wait in waits]
    values += [0.0] * (QUICK_SLOTS - len(waits))
    values += [
        float(packet.statuses & bit != 0)
        for bit in (
            FactStatus.POISON,
            FactStatus.SLIME,
            FactStatus.POLYMORPH,
            FactStatus.STUN,
            FactStatus.FROZEN,
            FactStatus.PROTECTION,
        )
    ]
    portal = packet.portal
    values += (
        [portal.dx / TARGET_RANGE, portal.dy / TARGET_RANGE, 1.0] if portal else [0.0, 0.0, 0.0]
    )
    for slot in range(PROP_SLOTS):
        prop = packet.props[slot] if slot < len(packet.props) else None
        if prop:
            values += [
                prop.dx / TARGET_RANGE,
                prop.dy / TARGET_RANGE,
                1.0,
                float(prop.kind & PropKind.EXPLOSIVE != 0),
                float(prop.kind & PropKind.BURNING != 0),
            ]
        else:
            values += [0.0] * PROP_FEATURES
    return values
