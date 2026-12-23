from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Any

_WAND = 1
_FLASK = 2
_WET = 1
_FIRE = 8
_LATER = frozenset({5, 7, 6, 8, 11, 10, 2, 1})
_AFTER_TEMPLE = frozenset({2, 1})
_STARTER_SLOTS = (1, 2)


class Achievement(StrEnum):
    GOLD = "gold"
    GOLD_50 = "gold_50"
    GOLD_200 = "gold_200"
    FIRE = "fire"
    BOMB_WAND = "bomb_wand"
    FIRE_BOMB = "fire_bomb"
    NEW_SPELL = "new_spell"
    SHOP = "shop"
    BUY = "buy"
    WAND_EDIT = "wand_edit"
    THREE_SPELLS = "three_spells"
    HOLD_FLASK = "hold_flask"
    SPRAY = "spray"
    THROW = "throw"
    WET = "wet"
    DOUSE = "douse"
    KICK = "kick"
    HURT_ENEMY = "hurt_enemy"
    FIRST_KILL = "first_kill"
    FLY = "fly"
    EXTRA_HP = "extra_hp"
    MOUNTAIN_HEAL = "mountain_heal"
    EAST_HALL = "east_hall"
    ENTER_MINES = "enter_mines"
    MOUNTAIN_MINES = "mountain_mines"
    ENTER_COAL_PITS = "enter_coal_pits"
    ENTER_SNOWY = "enter_snowy"
    ENTER_HIISI = "enter_hiisi"
    ENTER_JUNGLE = "enter_jungle"
    ENTER_VAULT = "enter_vault"
    ENTER_TEMPLE = "enter_temple"
    LAST_MOUNTAIN = "last_mountain"
    ENTER_LAB = "enter_lab"
    THE_WORK = "the_work"


class PathRank(IntEnum):
    NONE = 0
    EAST_HALL = 1
    ENTER_MINES = 2
    MOUNTAIN_MINES = 3
    ENTER_COAL_PITS = 4
    ENTER_SNOWY = 5
    ENTER_HIISI = 6
    ENTER_JUNGLE = 7
    ENTER_VAULT = 8
    ENTER_TEMPLE = 9
    LAST_MOUNTAIN = 10
    ENTER_LAB = 11
    THE_WORK = 12


ALL = tuple(Achievement)
PATH = (
    Achievement.EAST_HALL,
    Achievement.ENTER_MINES,
    Achievement.MOUNTAIN_MINES,
    Achievement.ENTER_COAL_PITS,
    Achievement.ENTER_SNOWY,
    Achievement.ENTER_HIISI,
    Achievement.ENTER_JUNGLE,
    Achievement.ENTER_VAULT,
    Achievement.ENTER_TEMPLE,
    Achievement.LAST_MOUNTAIN,
    Achievement.ENTER_LAB,
    Achievement.THE_WORK,
)
_PATH_RANK = {item: PathRank(i) for i, item in enumerate(PATH, start=1)}
_INDEX = {item: i for i, item in enumerate(ALL)}
NAMES = [item.value for item in ALL]


def bit(item: Achievement) -> int:
    return 1 << _INDEX[item]


def bitset(unlocked: set[Achievement]) -> int:
    value = 0
    for item in unlocked:
        value |= bit(item)
    return value


def from_bits(value: int) -> list[Achievement]:
    return [item for item in ALL if value & bit(item)]


def path_rank(unlocked: set[Achievement]) -> int:
    rank = int(PathRank.NONE)
    for item in unlocked:
        found = _PATH_RANK.get(item)
        if found is not None and int(found) > rank:
            rank = int(found)
    return rank


def path_name(unlocked: set[Achievement]) -> str:
    rank = path_rank(unlocked)
    if rank == int(PathRank.NONE):
        return ""
    return PATH[rank - 1].value


_KIND = {"EMPTY": 0, "WAND": 1, "FLASK": 2, "OTHER": 3}


def _kind(value: object) -> int:
    if isinstance(value, str):
        return _KIND.get(value.strip().upper(), 0)
    return int(value or 0)


def _stains(value: object) -> int:
    if isinstance(value, int):
        return value
    if not value:
        return 0
    flags = 0
    for name in str(value).lower().replace("+", " ").split():
        if name == "wet":
            flags |= _WET
        elif name == "fire":
            flags |= _FIRE
    return flags


def _spells(value: object) -> tuple[int, ...]:
    if value is None or value == "":
        return ()
    if isinstance(value, str):
        return tuple(int(part) for part in value.split(",") if part.strip().isdigit())
    return tuple(int(part) for part in value if int(part))


def _buttons(value: object) -> frozenset[str]:
    if isinstance(value, (set, frozenset, list, tuple)):
        return frozenset(str(part) for part in value)
    if not value:
        return frozenset()
    text = str(value).replace(",", "+")
    return frozenset(part for part in text.replace(" ", "").split("+") if part)


def _flag(value: object) -> bool:
    return value in (True, "True", "true", 1, "1")


def _float(value: object, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    return float(value)


def _int(value: object, default: int = 0) -> int:
    if value is None or value == "":
        return default
    return int(float(value))


@dataclass(slots=True)
class Step:
    biome_id: int = 0
    x: float = 0.0
    y: float = 0.0
    gold: int = 0
    hp: float = 0.0
    max_hp: float = 4.0
    held_slot: int = 1
    held_kind: int = _WAND
    in_workshop: bool = False
    stains: int = 0
    fly: float = 1.0
    fire: bool = False
    kick: bool = False
    spray: bool = False
    throw: bool = False
    wand_spells: tuple[int, ...] = ()
    enemy_hp: float | None = None
    reason: str = ""

    @classmethod
    def from_mapping(cls, info: Mapping[str, Any]) -> "Step":
        packet = info.get("telemetry")
        if packet is not None:
            buttons = packet.buttons
            enemy = packet.enemies[0].hp if packet.enemies else None
            return cls(
                biome_id=int(packet.biome_id),
                x=float(packet.x),
                y=float(packet.y),
                gold=int(packet.gold),
                hp=float(packet.hp),
                max_hp=float(packet.max_hp),
                held_slot=int(packet.held_slot),
                held_kind=int(packet.held_kind),
                in_workshop=bool(packet.in_workshop),
                stains=int(packet.stains),
                fly=float(packet.fly),
                fire="fire" in buttons,
                kick="kick" in buttons,
                spray="spray" in buttons,
                throw="throw" in buttons,
                wand_spells=_spells(packet.wand_spells),
                enemy_hp=None if enemy is None else float(enemy),
                reason=info.get("reason") or packet.reason.name.lower(),
            )
        buttons = _buttons(info.get("buttons"))
        fire = _flag(info.get("fire")) or "fire" in buttons
        alt = _int(info.get("alt"))
        enemy = info.get("enemy_hp")
        return cls(
            biome_id=_int(info.get("biome_id")),
            x=_float(info.get("x")),
            y=_float(info.get("y")),
            gold=_int(info.get("gold")),
            hp=_float(info.get("hp"), 4.0),
            max_hp=_float(info.get("max_hp"), 4.0),
            held_slot=_int(info.get("held_slot"), 1),
            held_kind=_kind(info.get("held_kind", _WAND)),
            in_workshop=_flag(info.get("in_workshop")),
            stains=_stains(info.get("stains")),
            fly=_float(info.get("fly"), 1.0),
            fire=fire,
            kick=alt == 1 or "kick" in buttons,
            spray=alt == 3 or "spray" in buttons,
            throw=alt == 4 or "throw" in buttons,
            wand_spells=_spells(info.get("wand_spells")),
            enemy_hp=None if enemy in (None, "") else float(enemy),
            reason=str(info.get("reason") or ""),
        )


@dataclass
class Life:
    unlocked: set[Achievement] = field(default_factory=set)
    seen: set[int] = field(default_factory=set)
    spawn: dict[int, tuple[int, ...]] = field(default_factory=dict)
    prev: Step | None = None
    on_fire: bool = False

    def observe(self, info: Mapping[str, Any]) -> int:
        step = Step.from_mapping(info)
        if step.biome_id:
            self.seen.add(step.biome_id)
        if step.held_kind == _WAND and step.held_slot in _STARTER_SLOTS:
            self.spawn.setdefault(step.held_slot, step.wand_spells)
        stains = step.stains
        if stains & _FIRE:
            self.on_fire = True
        self._maybe(Achievement.GOLD, step.gold > 0)
        self._maybe(Achievement.GOLD_50, step.gold >= 50)
        self._maybe(Achievement.GOLD_200, step.gold >= 200)
        self._maybe(Achievement.FIRE, step.fire)
        self._maybe(Achievement.BOMB_WAND, step.held_kind == _WAND and step.held_slot == 2)
        self._maybe(Achievement.FIRE_BOMB, Achievement.BOMB_WAND in self.unlocked and step.fire)
        self._maybe(Achievement.NEW_SPELL, self._new_spell(step))
        self._maybe(Achievement.SHOP, step.in_workshop)
        self._maybe(
            Achievement.BUY,
            step.in_workshop and self.prev is not None and step.gold < self.prev.gold,
        )
        self._maybe(
            Achievement.WAND_EDIT,
            step.in_workshop
            and self.prev is not None
            and self.prev.in_workshop
            and step.wand_spells != self.prev.wand_spells,
        )
        self._maybe(Achievement.THREE_SPELLS, len(set(step.wand_spells)) >= 3)
        self._maybe(Achievement.HOLD_FLASK, step.held_kind == _FLASK)
        self._maybe(Achievement.SPRAY, step.held_kind == _FLASK and step.spray)
        self._maybe(Achievement.THROW, step.held_kind == _FLASK and step.throw)
        self._maybe(Achievement.WET, bool(stains & _WET))
        self._maybe(
            Achievement.DOUSE, self.on_fire and not (stains & _FIRE) and bool(stains & _WET)
        )
        self._maybe(Achievement.KICK, step.kick)
        self._maybe(
            Achievement.HURT_ENEMY,
            self.prev is not None
            and self.prev.enemy_hp is not None
            and step.enemy_hp is not None
            and step.enemy_hp < self.prev.enemy_hp,
        )
        self._maybe(
            Achievement.FIRST_KILL,
            self.prev is not None
            and self.prev.enemy_hp is not None
            and self.prev.enemy_hp > 0
            and step.enemy_hp is None
            and step.gold > self.prev.gold
            and (step.fire or step.kick or self.prev.fire or self.prev.kick),
        )
        self._maybe(Achievement.FLY, step.fly < 0.95)
        self._maybe(Achievement.EXTRA_HP, step.max_hp > 4.01)
        self._maybe(
            Achievement.MOUNTAIN_HEAL,
            step.biome_id == 4
            and self.prev is not None
            and step.hp > self.prev.hp
            and step.max_hp <= self.prev.max_hp + 0.01,
        )
        self._maybe(Achievement.EAST_HALL, step.biome_id == 0 and step.y < 0 and 200 < step.x < 900)
        self._maybe(Achievement.ENTER_MINES, step.biome_id == 12)
        self._maybe(
            Achievement.MOUNTAIN_MINES,
            step.biome_id == 4 and 12 in self.seen and self.seen.isdisjoint(_LATER),
        )
        self._maybe(Achievement.ENTER_COAL_PITS, step.biome_id == 5)
        self._maybe(Achievement.ENTER_SNOWY, step.biome_id == 7)
        self._maybe(Achievement.ENTER_HIISI, step.biome_id == 6)
        self._maybe(Achievement.ENTER_JUNGLE, step.biome_id == 8)
        self._maybe(Achievement.ENTER_VAULT, step.biome_id == 11)
        self._maybe(Achievement.ENTER_TEMPLE, step.biome_id == 10)
        self._maybe(
            Achievement.LAST_MOUNTAIN,
            step.biome_id == 4 and 10 in self.seen and self.seen.isdisjoint(_AFTER_TEMPLE),
        )
        self._maybe(Achievement.ENTER_LAB, step.biome_id == 2)
        self._maybe(Achievement.THE_WORK, step.biome_id == 1 or step.reason == "won")
        self.prev = step
        return bitset(self.unlocked)

    def _new_spell(self, step: Step) -> bool:
        if step.held_kind != _WAND or step.held_slot not in self.spawn:
            return False
        return step.wand_spells != self.spawn[step.held_slot]

    def _maybe(self, item: Achievement, ok: bool) -> None:
        if ok:
            self.unlocked.add(item)

    def key(self, y: float) -> tuple[int, int, float]:
        return path_rank(self.unlocked), len(self.unlocked), y

    def ready(self) -> bool:
        return Achievement.ENTER_MINES in self.unlocked
