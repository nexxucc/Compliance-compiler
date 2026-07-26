"""Per-zone plant state: latest sensor values, rolling history for trend
analysis, active permits, and zone adjacency."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field


@dataclass
class Permit:
    permit_id: str
    permit_type: str
    zone: str
    issued_t: float
    state: str = "active"


@dataclass
class ZoneState:
    latest: dict[str, float] = field(default_factory=dict)
    history: deque = field(default_factory=lambda: deque(maxlen=240))  # (t, {param: val})


class PlantState:
    def __init__(self, zones_config: dict):
        self.adjacency: dict[str, list[str]] = {
            z["id"]: z.get("adjacent", []) for z in zones_config["zones"]
        }
        self.zone_names: dict[str, str] = {
            z["id"]: z.get("name", z["id"]) for z in zones_config["zones"]
        }
        self.zones: dict[str, ZoneState] = {z["id"]: ZoneState() for z in zones_config["zones"]}
        self.permits: dict[str, Permit] = {}
        self.t: float = 0.0

    # ---- stream ingestion ---------------------------------------------- #
    def update(self, item: dict) -> None:
        self.t = float(item["t_min"])
        if item["type"] == "sensor":
            zs = self.zones.setdefault(item["zone"], ZoneState())
            zs.latest.update(item["values"])
            zs.history.append((self.t, dict(item["values"])))
        elif item["type"] == "event":
            if item.get("event") == "permit_issued":
                self.permits[item["permit_id"]] = Permit(
                    permit_id=item["permit_id"], permit_type=item["permit_type"],
                    zone=item["zone"], issued_t=self.t)
            elif item.get("event") == "permit_closed":
                p = self.permits.get(item.get("permit_id", ""))
                if p:
                    p.state = "expired"

    # ---- queries the evaluator uses ------------------------------------ #
    def value(self, zone: str, param: str) -> float | None:
        zs = self.zones.get(zone)
        return None if zs is None else zs.latest.get(param)

    def trend(self, zone: str, param: str, window_min: float) -> tuple[float, float] | None:
        """Least-squares slope (units/min) over the recent window.
        Returns (slope, current_value) or None if <3 points."""
        zs = self.zones.get(zone)
        if zs is None:
            return None
        pts = [(t, vals[param]) for t, vals in zs.history
               if param in vals and t >= self.t - window_min]
        if len(pts) < 3:
            return None
        n = len(pts)
        sx = sum(t for t, _ in pts)
        sy = sum(v for _, v in pts)
        sxx = sum(t * t for t, _ in pts)
        sxy = sum(t * v for t, v in pts)
        denom = n * sxx - sx * sx
        if denom == 0:
            return None
        slope = (n * sxy - sx * sy) / denom
        return slope, pts[-1][1]

    def permits_active(self, permit_type: str, zone: str, where: str,
                       state: str = "active") -> list[Permit]:
        """Permits of a type in a given lifecycle state relative to `zone`:
        same_zone / adjacent / any."""
        out = []
        for p in self.permits.values():
            if p.state != state or p.permit_type != permit_type:
                continue
            if where == "same_zone" and p.zone == zone:
                out.append(p)
            elif where == "adjacent" and p.zone in self.adjacency.get(zone, []):
                out.append(p)
            elif where == "any":
                out.append(p)
        return out
