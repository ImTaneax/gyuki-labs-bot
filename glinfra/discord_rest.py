"""Minimal, rate-limit-aware Discord REST client (official bot API only)."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

import os

# Override with DISCORD_API_BASE (e.g. https://discordapp.com/api/v9 when a proxy rewrites discord.com).
API = os.environ.get("DISCORD_API_BASE", "https://discord.com/api/v10")
USER_AGENT = "DiscordBot (https://github.com/ImTaneax/VIctory-RTX3050-4gb, 1.0) gyuki-labs-community"
log = logging.getLogger("glinfra.rest")


class DiscordHTTPError(RuntimeError):
    def __init__(self, status: int, method: str, path: str, body: Any):
        self.status, self.method, self.path, self.body = status, method, path, body
        super().__init__(f"{method} {path} -> HTTP {status}: {body}")


class DiscordREST:
    def __init__(self, token: str, *, transport: httpx.BaseTransport | None = None, max_retries: int = 5):
        if not token:
            raise ValueError("a bot token is required (set DISCORD_BOT_TOKEN)")
        self._client = httpx.Client(
            base_url=os.environ.get("DISCORD_API_BASE", API), transport=transport, timeout=30,
            headers={"Authorization": f"Bot {token}", "User-Agent": USER_AGENT},
        )
        self.max_retries = max_retries

    def close(self) -> None:
        self._client.close()

    def request(self, method: str, path: str, *, json_body: Any = None, files: list[Path] | None = None,
                reason: str | None = None, params: dict | None = None) -> Any:
        headers = {}
        if reason:
            headers["X-Audit-Log-Reason"] = quote(reason[:512])
        for attempt in range(self.max_retries + 1):
            if files:
                data = {"payload_json": json.dumps(json_body or {})}
                multipart = [(f"files[{i}]", (p.name, p.read_bytes(), "image/png")) for i, p in enumerate(files)]
                resp = self._client.request(method, path, data=data, files=multipart, headers=headers, params=params)
            else:
                resp = self._client.request(method, path, json=json_body, headers=headers, params=params)
            if resp.status_code == 429:
                body = resp.json() if resp.content else {}
                wait = float(body.get("retry_after", resp.headers.get("Retry-After", 1)))
                log.warning("rate limited on %s %s, waiting %.2fs", method, path, wait)
                time.sleep(min(wait, 60) + 0.1)
                continue
            if resp.status_code >= 500 and attempt < self.max_retries:
                time.sleep(2 ** attempt)
                continue
            if resp.status_code >= 400:
                try:
                    body = resp.json()
                except ValueError:
                    body = resp.text
                raise DiscordHTTPError(resp.status_code, method, path, body)
            # Respect the bucket proactively when it is exhausted.
            if resp.headers.get("X-RateLimit-Remaining") == "0":
                time.sleep(min(float(resp.headers.get("X-RateLimit-Reset-After", 0.5)), 10))
            return resp.json() if resp.content else None
        raise DiscordHTTPError(429, method, path, "rate limit retries exhausted")
