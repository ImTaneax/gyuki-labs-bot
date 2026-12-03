"""Answer questions only from verified sources (FAQ, known issues, benchmark DB).

Scoring is lexical (no AI service, no data leaves the server). If nothing scores high
enough the caller must hand the question to a human.
"""
from __future__ import annotations

import re

STOP = set("a an the is are am i my me to of in on for it this that do does how why what which can with my your be "
           "and or not get getting have has when where will would should could ist ein eine der die das und ich mein "
           "warum wie was geht läuft funktioniert".split())
SYNONYMS = {"fps": ["performance", "slow", "lag", "laggy", "frame"], "black": ["blank", "dark", "schwarz"],
            "textures": ["texture", "missing", "faces", "heads", "invisible"], "white": ["weiß", "weiss"],
            "shader": ["shaders", "precompile", "precache", "warm", "warmup", "compile"],
            "memory": ["ram", "pagefile", "commit", "speicher"], "logs": ["log", "output", "diagnose", "diagnostic"]}
STATUS = {
    "confirmed": "✅ Confirmed supported (reference hardware, measured by the developer)",
    "community": "🙋 Reported by the community (not verified)",
    "verified": "🔁 Reproduced / developer-verified community result",
    "untested": "❔ Not tested yet",
    "known": "⚠️ Known issue",
}
REFERENCE_GPU = re.compile(r"\brtx\s*3050\b.*\blaptop\b|\blaptop\b.*\brtx\s*3050\b", re.I)
GPU_IN_TEXT = re.compile(r"\b(rtx|gtx|rx|arc|radeon|geforce)\s*-?\s*([a-z]?\d{3,4}\s*(?:ti|super|xt|xtx)?)", re.I)


def tokens(text: str) -> set[str]:
    words = {w for w in re.findall(r"[a-zäöüß0-9]+", text.lower()) if w not in STOP and len(w) > 1}
    for key, syns in SYNONYMS.items():
        if key in words or words & set(syns):
            words |= {key, *syns}
    return words


def best_faq(question: str, faq: list[dict], known: list[dict], threshold: float = 0.2) -> list[dict]:
    q = tokens(question)
    scored = []
    for e in faq:
        doc = tokens(e["q"] + " " + e["key"].replace("-", " ")) | (tokens(e["a"]) & q)
        score = len(q & doc) / max(len(q), 1)
        scored.append((score, {"type": "faq", **e}))
    for e in known:
        doc = tokens(e["title"] + " " + e["details"] + " " + e["key"].replace("-", " "))
        score = len(q & doc) / max(len(q), 1)
        scored.append((score, {"type": "known", **e}))
    scored.sort(key=lambda s: -s[0])
    return [d for s, d in scored if s >= threshold][:3]


def extract_gpu(question: str) -> str | None:
    m = GPU_IN_TEXT.search(question)
    return f"{m.group(1).upper()} {m.group(2).upper().replace(' ', '')}" if m else None


def gpu_status(question: str, rows: list[dict]) -> tuple[str, str] | None:
    """Return (status key, explanation) for a GPU named in the question, from real data only."""
    gpu = extract_gpu(question)
    if not gpu:
        return None
    if REFERENCE_GPU.search(question) or gpu.replace(" ", "") == "RTX3050" and "laptop" in question.lower():
        return "confirmed", "The RTX 3050 Laptop 4 GB is the developer's test machine. Measured numbers: `/status`."
    key = gpu.split()[-1]
    matches = [r for r in rows if extract_gpu(str(r.get("gpu",""))) == gpu and ("laptop" not in question.lower() or "laptop" in r["gpu"].lower())]
    if not matches:
        return "untested", (f"No results for **{gpu}** yet. It is made and measured for NVIDIA RTX; other cards are not verified. "
                            "If you try it, please share `/benchmark submit`.")
    verified = [r for r in matches if r.get("verification") in ("reproduced", "dev_verified")]
    selected = verified or matches
    sample = f" Single reported sample: {selected[0]['avg_fps']:g} fps (settings-dependent)." if len(selected) == 1 else ""
    return ("verified" if verified else "community",
            f"{len(matches)} result(s) for **{gpu}** — {len(verified)} verified; {len(matches)-len(verified)} self-reported.{sample} "
            f"No pooled FPS across differing test conditions. Details: /compatibility gpu:{key}.")
