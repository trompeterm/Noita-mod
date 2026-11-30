"""Seeded room augmentation for editor-grid scenarios.

The randomization itself lives in the mod (``mod/files/editor/augment.lua``) and is
run here through lupa, so a seed produces the same variant in Python previews as in
the game. Only grid rooms (the Room Editor's 256 x 160, 8-pixel-aligned layout)
can be augmented; hand-written pixel rooms raise :class:`AugmentError`.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from lupa.lua51 import LuaRuntime

from noita_rl.contracts import default_mod_source_path

INFO_KEYS = ("seed", "strength", "attempts", "mirrored", "materials_swapped", "platforms", "fallback", "reason")


class AugmentError(ValueError):
    """The scenario cannot be converted to an editor blueprint."""


class RoomAugmenter:
    def __init__(self, mod_dir: Path | None = None) -> None:
        editor = Path(mod_dir or default_mod_source_path()) / "files" / "editor"
        self._lua = LuaRuntime(unpack_returned_tuples=True)
        self._lua.execute((editor / "model.lua").read_text(encoding="utf-8"))
        self._lua.execute((editor / "augment.lua").read_text(encoding="utf-8"))
        self._model = self._lua.globals().EditorModel
        # Always return two values so failures (nil, reason) unpack like successes.
        self._from_scenario = self._lua.eval("function(s) local r, e = EditorModel.from_scenario(s); return r, e end")

    def _to_lua(self, value: Any) -> Any:
        return self._lua.table_from(value, recursive=True) if isinstance(value, (dict, list)) else value

    def blueprint(self, scenario: dict[str, Any]) -> Any:
        room, reason = self._from_scenario(self._to_lua(scenario))
        if room is None:
            raise AugmentError(f"{scenario.get('id', '?')}: {reason}")
        return room

    def variant_seed(self, base: int, index: int) -> int:
        return int(self._model.variant_seed(base, index))

    def is_holdout_seed(self, seed: int) -> bool:
        return bool(self._model.is_holdout_seed(seed))

    def seeds(self, base: int, count: int, split: Literal["train", "eval", "all"] = "train") -> Iterator[int]:
        """``count`` variant seeds derived from ``base``; "train" skips held-out seeds, "eval" yields only them."""
        index = produced = 0
        while produced < count:
            seed = self.variant_seed(base, index)
            index += 1
            if split == "all" or self.is_holdout_seed(seed) == (split == "eval"):
                produced += 1
                yield seed

    def augment(
        self, scenario: dict[str, Any], seed: int, strength: float = 1.0, **params: Any
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return (variant scenario, info). Rewards, loadout, seed and limits are kept from the original."""
        room = self.blueprint(scenario)
        options = self._to_lua({"strength": strength, **params})
        variant, info = self._model.augment(room, seed, options)
        generated = json.loads(self._model.json(self._model.to_scenario(variant)))

        out = copy.deepcopy(scenario)
        out["room"]["tiles"] = generated["room"]["tiles"]
        out["room"]["spawns"] = generated["room"]["spawns"]
        new_conditions = iter(generated["termination"]["success_conditions"])
        for condition in out["termination"]["success_conditions"]:
            if condition["type"] == "reach_region":
                replacement = next((c for c in new_conditions if c["type"] == "reach_region"), None)
                if replacement is not None:
                    condition["rect"] = replacement["rect"]

        details = {key: info[key] for key in INFO_KEYS if info[key] is not None}
        details["description"] = str(self._model.describe_variant(info))
        out["description"] = f"{scenario.get('description', '')} [{details['description']}]".strip()
        return out, details

