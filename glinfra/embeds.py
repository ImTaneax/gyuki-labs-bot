"""Build Discord API embed/message payloads from content YAML.

Output is plain JSON-compatible dicts (Discord REST format) so the provisioner,
the GitHub release notifier and the bot all share one renderer.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable

from . import brand

MARKER_PREFIX = "gl:"
_CHANNEL_REF = re.compile(r"<#([a-z0-9-]+)>")

# Discord limits
LIMITS = {"title": 256, "description": 4096, "field_name": 256, "field_value": 1024,
          "fields": 25, "footer": 2048, "embeds": 10, "total": 6000}


def truncate(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def resolve_channel_refs(text: str, resolver: Callable[[str], str | None] | None) -> str:
    """Replace <#channel-name> with <#id>; unknown names become #channel-name."""
    def sub(m: re.Match) -> str:
        cid = resolver(m.group(1)) if resolver else None
        return f"<#{cid}>" if cid else f"#{m.group(1)}"
    return _CHANNEL_REF.sub(sub, text or "")


def build_embed(spec: dict[str, Any], resolver=None, footer: str | None = None) -> dict[str, Any]:
    e: dict[str, Any] = {"color": brand.color(spec.get("color"))}
    if spec.get("title"):
        e["title"] = truncate(spec["title"], LIMITS["title"])
    if spec.get("url"):
        e["url"] = spec["url"]
    if spec.get("description"):
        e["description"] = truncate(resolve_channel_refs(spec["description"].strip(), resolver), LIMITS["description"])
    fields = []
    for f in spec.get("fields", [])[: LIMITS["fields"]]:
        fields.append({"name": truncate(f["name"], LIMITS["field_name"]),
                       "value": truncate(resolve_channel_refs(str(f["value"]).strip(), resolver), LIMITS["field_value"]),
                       "inline": bool(f.get("inline", False))})
    if fields:
        e["fields"] = fields
    for kind in ("image", "thumbnail"):
        ref = spec.get(kind)
        if ref:
            e[kind] = {"url": f"attachment://{brand.IMAGES[ref]}" if ref in brand.IMAGES else ref}
    ft = spec.get("footer") or footer
    if ft:
        e["footer"] = {"text": truncate(ft, LIMITS["footer"])}
    if spec.get("timestamp"):
        e["timestamp"] = spec["timestamp"]
    return e


def embed_size(e: dict[str, Any]) -> int:
    n = len(e.get("title", "")) + len(e.get("description", "")) + len(e.get("footer", {}).get("text", ""))
    for f in e.get("fields", []):
        n += len(f["name"]) + len(f["value"])
    return n


def link_buttons(buttons: list[dict[str, str]]) -> list[dict[str, Any]]:
    if not buttons:
        return []
    row = [{"type": 2, "style": 5, "label": truncate(b["label"], 80), "url": b["url"]} for b in buttons[:5]]
    return [{"type": 1, "components": row}]


def content_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def build_message(key: str, content: dict[str, Any], resolver=None) -> dict[str, Any]:
    """A managed message. The last embed's footer carries `gl:<key>:<hash>` so the
    provisioner can find it again and tell whether it changed."""
    embeds = [build_embed(s, resolver) for s in content.get("embeds", [])][: LIMITS["embeds"]]
    if not embeds:
        raise ValueError(f"message {key!r} has no embeds")
    payload = {"embeds": embeds, "components": link_buttons(content.get("buttons", [])),
               "allowed_mentions": {"parse": []}}
    files = attached_files(embeds)
    h = content_hash(payload)
    embeds[-1]["footer"] = {"text": f"{brand.FOOTER} · {MARKER_PREFIX}{key}:{h}"}
    total = sum(embed_size(e) for e in embeds)
    if total > LIMITS["total"]:
        raise ValueError(f"message {key!r} is {total} characters; Discord allows {LIMITS['total']}")
    if files:
        payload["_files"] = files  # local file names under assets/png, sent as multipart
    return payload


def attached_files(embeds: list[dict[str, Any]]) -> list[str]:
    names = []
    for e in embeds:
        for kind in ("image", "thumbnail"):
            url = (e.get(kind) or {}).get("url", "")
            if url.startswith("attachment://"):
                names.append(url[len("attachment://"):])
    return sorted(set(names))


def find_marker(message: dict[str, Any]) -> tuple[str, str] | None:
    for e in message.get("embeds", []):
        text = (e.get("footer") or {}).get("text", "")
        m = re.search(r"gl:([a-z0-9-]+):([0-9a-f]{12})", text)
        if m:
            return m.group(1), m.group(2)
    return None


def faq_embeds(content: dict[str, Any]) -> dict[str, Any]:
    fields = [{"name": e["q"], "value": e["a"]} for e in content["entries"]]
    return {"embeds": [{"title": "Frequently asked questions", "color": "light",
                        "description": "Confirmed answers only. Use `/faq` to search.", "fields": fields}]}


def known_issue_embeds(content: dict[str, Any]) -> dict[str, Any]:
    fields = [{"name": f"{e['title']} — {e['status']}", "value": e["details"]} for e in content["entries"]]
    return {"embeds": [{"title": "Known issues", "color": "warning",
                        "description": "Problems we know about. Please don't report these again — add details to the existing bug post instead.",
                        "fields": fields}]}


def status_embeds(status: dict[str, Any]) -> dict[str, Any]:
    hw = status["reference_hardware"]
    fields = [{"name": m["label"], "value": f"**{m['median_fps']} fps** median — {m['scenario']}\n_source: {m['source']}_"}
              for m in status["measurements"]]
    fields.append({"name": "Current limit", "value": status["current_limit"]})
    return {"embeds": [{
        "title": f"Road to {status['goal_fps']} FPS",
        "color": "steel",
        "description": (f"Measured on **{hw['gpu']}**, {hw['cpu']}, {hw['ram']} RAM.\n"
                        f"Profile: {hw['profile']}.\nOnly verified measurements are shown. No dates are promised."),
        "fields": fields,
        "footer": f"Last verified {status['last_verified']}",
    }]}
