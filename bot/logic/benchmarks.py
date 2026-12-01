"""Benchmark records: validation, verification levels, aggregation."""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

VERIFICATION = {
    "self_reported": "🙋 Self-reported",
    "reproduced": "🔁 Reproduced",
    "dev_verified": "✅ Developer verified",
    "not_comparable": "⚠️ Not comparable",
}


class BenchmarkError(ValueError):
    pass


def _num(value: str, name: str, lo: float, hi: float, optional: bool = False) -> float | None:
    value = (value or "").strip().replace(",", ".")
    if not value:
        if optional:
            return None
        raise BenchmarkError(f"{name} is required.")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:fps|gb|g)?", value, flags=re.I)
    if not m:
        raise BenchmarkError(f"{name}: '{value}' is not a number.")
    v = float(m.group(1))
    if not lo <= v <= hi:
        raise BenchmarkError(f"{name} must be between {lo:g} and {hi:g}.")
    return v


@dataclass
class Benchmark:
    gpu: str
    vram_gb: float
    cpu: str
    ram_gb: float
    release: str
    avg_fps: float
    low1_fps: float | None
    resolution: str
    settings: str
    framegen: bool
    upscaler: str
    scenario: str
    stability: str
    issues: str = ""
    ram_used_gb: float | None = None
    vram_used_gb: float | None = None

    @property
    def vendor(self) -> str:
        g = self.gpu.lower()
        if any(k in g for k in ("rtx", "gtx", "nvidia", "geforce")):
            return "NVIDIA"
        if any(k in g for k in ("radeon", "rx ", "amd")):
            return "AMD"
        if any(k in g for k in ("arc", "intel", "iris")):
            return "Intel"
        return "Other"


def parse_hardware(gpu: str, vram: str, cpu: str, ram: str, release: str) -> dict:
    if len(gpu.strip()) < 3 or len(cpu.strip()) < 3:
        raise BenchmarkError("Please name your GPU and CPU model.")
    if not re.fullmatch(r"[\w.\-+ ]{1,40}", release.strip()):
        raise BenchmarkError("Release: use the version/tag, e.g. v0.1.0.")
    return {"gpu": gpu.strip()[:60], "vram_gb": _num(vram, "VRAM", 1, 64), "cpu": cpu.strip()[:60],
            "ram_gb": _num(ram, "RAM", 4, 512), "release": release.strip()}


def parse_result(avg: str, low1: str, resolution: str, settings: str, scenario: str) -> dict:
    res = resolution.strip().lower().replace(" ", "")
    if not re.fullmatch(r"\d{3,4}x\d{3,4}(->\d{3,4}x\d{3,4})?", res):
        raise BenchmarkError("Resolution: use e.g. 1920x1080 or 1113x626->1920x1080.")
    a = _num(avg, "Average FPS", 0.1, 1000)
    l1 = _num(low1, "1% low", 0, 1000, optional=True)
    if l1 is not None and l1 > a:
        raise BenchmarkError("1% low cannot be higher than the average.")
    if len(scenario.strip()) < 4:
        raise BenchmarkError("Describe the scenario (e.g. walking downtown, driving).")
    return {"avg_fps": a, "low1_fps": l1, "resolution": res, "settings": settings.strip()[:200],
            "scenario": scenario.strip()[:200]}


def summarize(rows: list[dict]) -> dict:
    """Aggregate per GPU. Only comparable (not 'not_comparable') entries count."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("verification") == "not_comparable":
            continue
        groups.setdefault(r["gpu"], []).append(r)
    out = {}
    for gpu, items in groups.items():
        fps = [i["avg_fps"] for i in items]
        best = max((i.get("verification", "self_reported") for i in items),
                   key=lambda v: list(VERIFICATION).index(v) if v in VERIFICATION else 0)
        out[gpu] = {"count": len(items), "median_fps": round(statistics.median(fps), 1),
                    "min_fps": min(fps), "max_fps": max(fps), "best_verification": best}
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["median_fps"]))
