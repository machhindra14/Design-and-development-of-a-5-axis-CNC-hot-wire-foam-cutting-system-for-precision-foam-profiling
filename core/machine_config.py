"""Machine description: axes, offsets, travel limits, tower geometry.

!!  The default numbers below are PLACEHOLDERS (travel 0-300 mm, tower spacing 400 mm ...).
!!  Replace them with your machine's real values (GUI panel, or save/load a JSON file).

Axis names here are LOGICAL names used by the CAM software (X, Y, U, V). The letter
that will appear in G-code is `gcode_letter` (empty = same as the name); it is only used
in Milestone 4, so a different firmware mapping never touches the toolpath maths.

Future 5th axis: add an AxisSpec(kind="rotary", tower=None, ...) to `axes`.
"""
from __future__ import annotations
import json
from dataclasses import dataclass, field, asdict


@dataclass
class AxisSpec:
    name: str
    tower: str | None = None       # "left" / "right" / None (e.g. a rotary axis)
    role: str = ""                 # "horizontal" / "vertical" / "rotary"
    kind: str = "linear"           # "linear" (mm) or "rotary" (degrees)
    min_pos: float = 0.0           # machine travel limits
    max_pos: float = 300.0
    offset: float = 0.0            # added to profile coordinates -> machine coordinates
    gcode_letter: str = ""         # Milestone 4

    @property
    def letter(self) -> str:
        return self.gcode_letter or self.name


def default_axes() -> list[AxisSpec]:
    return [AxisSpec("X", "left", "horizontal"), AxisSpec("Y", "left", "vertical"),
            AxisSpec("U", "right", "horizontal"), AxisSpec("V", "right", "vertical")]


@dataclass
class MachineConfig:
    axes: list[AxisSpec] = field(default_factory=default_axes)
    tower_spacing_mm: float = 400.0     # distance between the left and right tower planes (PLACEHOLDER)
    max_feed_mm_min: float = 1000.0     # speed limit of each tower (PLACEHOLDER)
    resolution_mm: float = 0.0125       # smallest step the machine can make (PLACEHOLDER)
    max_wire_angle_deg: float = 30.0    # warn if the wire leans more than this from the tower normal
    jump_factor: float = 5.0            # segment > jump_factor x median length  -> suspicious jump
    max_speed_ratio: float = 20.0       # tower speed ratio above this -> suspicious correspondence

    def axis(self, name: str) -> AxisSpec:
        for a in self.axes:
            if a.name == name:
                return a
        raise KeyError(f"No axis named '{name}' in the machine configuration")

    def tower_axes(self, tower: str) -> tuple[AxisSpec, AxisSpec]:
        """(horizontal, vertical) linear axes of a tower."""
        cand = [a for a in self.axes if a.tower == tower and a.kind == "linear"]
        h = [a for a in cand if a.role == "horizontal"]
        v = [a for a in cand if a.role == "vertical"]
        if len(h) != 1 or len(v) != 1:
            raise ValueError(f"Tower '{tower}' needs exactly one horizontal and one vertical linear axis")
        return h[0], v[0]

    # ---- persistence --------------------------------------------------------
    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> "MachineConfig":
        d = json.loads(text)
        d["axes"] = [AxisSpec(**a) for a in d["axes"]]
        return cls(**d)

    def save(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.to_json())

    @classmethod
    def load(cls, path: str) -> "MachineConfig":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_json(f.read())
