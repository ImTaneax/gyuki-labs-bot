"""Analyse a victory.exe log (untrusted text). Pure function, no I/O, never executes anything.

Line formats come from the VIctory-RTX3050-4gb sources (apps/victory/src/defaults.rs,
run.rs, translate.rs, crates/victory-gpu/src/host.rs). Findings are split into
observations (facts read from the log), detected problems (known error markers) and
possible causes (only those documented in config/content/faq.yaml / known_issues.yaml).
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

MAX_BYTES = 8 * 1024 * 1024
MAX_LINES = 400_000

RX = {
    "version": re.compile(r"^\s*victory\s+(\S+)\s+\(victory\.exe SHA-256 ([0-9a-fA-F]{64})\)"),
    "settings": re.compile(r"^\s*settings\s+(\d+) of the measured defaults applied \((.+?), VRAM (\d+) MiB"),
    "console": re.compile(r"^\s*console\s+(.+?)\s*$"),
    "memory_warning": re.compile(r"^\s*memory\s+WARNING: only ([\d.]+) GB of commit left"),
    "shader_index": re.compile(r"^\s*shader index\s+(.+?)\s*$"),
    "frame_gen": re.compile(r"^\s*frame gen\s+(.+?)\s*$"),
    "cache_dir": re.compile(r"^\s*cache_dir\s*:\s*(.+?)\s*$"),
    "env_error": re.compile(r"VIctory: (VICTORY_[A-Z0-9_]+)=.*?: expected"),
    "panic": re.compile(r"thread '([^']*)' panicked at (.+)"),
    "device_removed": re.compile(r"device-removed data|DXGI_ERROR_DEVICE_(REMOVED|HUNG|RESET)|0x887A000[567]|GetDeviceRemovedReason|device: Err", re.I),
    "out_of_memory": re.compile(r"E_OUTOFMEMORY|0x8007000E|out of memory|OutOfMemory", re.I),
    "pipeline_fail": re.compile(r"^\s*pipeline \d+ \S+: (.+)$"),
    "level": re.compile(r"\b(ERROR|WARN)\b"),
}

# Documented remedies (FAQ keys). Only these are ever suggested.
REMEDY = {
    "memory_warning": ("memory-warning", "Pagefile too small: set it to “System managed” on an SSD."),
    "series_x_low_vram": ("white-picture", "Series X profile on a ≤6 GB card: use the current release (Series S default)."),
    "no_settings": ("which-build", "No `settings` line: an older victory.exe ran or the launcher overrides the defaults."),
    "shader_index_missing": ("first-start-slow", "Shaders not indexed yet: run `victory.exe shaders \"<game folder>\"` once."),
    "missing_heads": ("missing-heads", "Shader-program index missing (heads/faces): run the `shaders` command."),
}


@dataclass
class LogReport:
    lines: int = 0
    truncated: bool = False
    observations: dict = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    causes: list[tuple[str, str]] = field(default_factory=list)   # (faq key, text)
    top_errors: list[tuple[str, int]] = field(default_factory=list)
    top_warnings: list[tuple[str, int]] = field(default_factory=list)
    privacy: list[str] = field(default_factory=list)

    @property
    def needs_human(self) -> bool:
        return bool(self.problems) and not self.causes


def _norm(line: str) -> str:
    line = re.sub(r"^\S*\d{4}-\d\d-\d\dT[\d:.]+Z?\s*", "", line)          # timestamps
    line = re.sub(r"0x[0-9a-fA-F]+|\b\d+(\.\d+)?\b", "#", line)            # numbers/addresses
    return line.strip()[:160]


def analyse(text: str) -> LogReport:
    rep = LogReport()
    errors: Counter = Counter()
    warns: Counter = Counter()
    obs = rep.observations
    flags: set[str] = set()
    for i, raw in enumerate(text.splitlines()):
        if i >= MAX_LINES:
            rep.truncated = True
            break
        rep.lines += 1
        line = raw.rstrip()
        if (m := RX["version"].search(line)):
            obs["build"] = m.group(1)
            obs["sha256"] = m.group(2).lower()
        elif (m := RX["settings"].search(line)):
            obs["defaults_applied"] = int(m.group(1))
            obs["gpu"] = m.group(2).strip()
            obs["vram_mib"] = int(m.group(3))
        elif (m := RX["console"].search(line)):
            obs["console_profile"] = m.group(1)
        elif (m := RX["memory_warning"].search(line)):
            obs["commit_left_gb"] = float(m.group(1))
            flags.add("memory_warning")
        elif (m := RX["shader_index"].search(line)):
            obs["shader_index"] = m.group(1)[:120]
            if m.group(1).startswith("none in the cache"):
                flags.add("shader_index_missing")
        elif (m := RX["frame_gen"].search(line)):
            obs["frame_generation"] = m.group(1)[:120]
        elif (m := RX["cache_dir"].search(line)):
            obs["cache_dir_set"] = True   # path itself is private, never echoed
        if (m := RX["env_error"].search(line)):
            rep.problems.append(f"Invalid setting value for `{m.group(1)}`")
        if (m := RX["panic"].search(line)):
            flags.add("panic")
            obs.setdefault("panic", "panic marker detected")
        if RX["device_removed"].search(line):
            flags.add("device_removed")
        if RX["out_of_memory"].search(line):
            flags.add("oom")
        if (m := RX["pipeline_fail"].search(line)):
            errors["pipeline failure marker"] += 1
        if (m := RX["level"].search(line)):
            label = "device reset" if RX["device_removed"].search(line) else "out of memory" if RX["out_of_memory"].search(line) else "other log marker"
            (errors if m.group(1) == "ERROR" else warns)[label] += 1

    # Detected problems (facts) -------------------------------------------------
    if "device_removed" in flags:
        rep.problems.append("GPU device removed/reset (the graphics driver dropped the device)")
    if "oom" in flags:
        rep.problems.append("Out-of-memory error reported")
    if "panic" in flags:
        rep.problems.append(f"victory.exe crashed (panic: {obs['panic']})")
    if "memory_warning" in flags:
        rep.problems.append(f"Low commit memory: only {obs['commit_left_gb']} GB left (RAM + pagefile)")
    if "shader_index_missing" in flags:
        rep.problems.append("Shader index was empty at start")
    if obs.get("console_profile", "").lower().endswith("series x") and obs.get("vram_mib", 99999) <= 6144:
        flags.add("series_x_low_vram")
        rep.problems.append("Series X profile on a card with ≤6 GB VRAM")
    if "build" in obs and "defaults_applied" not in obs:
        flags.add("no_settings")
        rep.problems.append("No `settings` line: measured defaults were not applied")
    if not obs.get("build"):
        rep.problems.append("No victory.exe header found — is this the right log? (the first lines of victory.exe's output)")

    for key in ("memory_warning", "series_x_low_vram", "no_settings", "shader_index_missing"):
        if key in flags:
            rep.causes.append(REMEDY[key])
    rep.top_errors = errors.most_common(5)
    rep.top_warnings = warns.most_common(5)

    # Privacy check: tell the user, never echo the data.
    from glinfra.sanitize import _RULES  # local import keeps this module dependency-light
    names = {r"<discord-token>": "a Discord token", "<github-token>": "a GitHub token", r"\1<user>": "user names in file paths",
             "<email>": "an e-mail address", "<ip>": "IP addresses", r"\1=<redacted>": "passwords/keys or machine names"}
    for pattern, repl in _RULES:
        if pattern.search(text):
            label = names.get(repl, "personal data")
            if label not in rep.privacy:
                rep.privacy.append(label)
    return rep


def decode(data: bytes) -> str:
    for enc in ("utf-8", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
