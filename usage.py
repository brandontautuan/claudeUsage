"""Fetch Claude subscription usage from Anthropic's OAuth endpoint."""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Any


USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
KEYCHAIN_SERVICE = "Claude Code-credentials"


@dataclass
class UsageWindow:
    label: str
    utilization: float
    resets_at: datetime | None


@dataclass
class UsageSnapshot:
    primary_pct: int
    windows: list[UsageWindow]
    fetched_at: datetime
    error: str | None = None


def _read_oauth_token() -> str:
    raw = subprocess.check_output(
        ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
        text=True,
    )
    payload = json.loads(raw)
    token = payload.get("claudeAiOauth", {}).get("accessToken")
    if not token:
        raise RuntimeError("No Claude OAuth token found in Keychain")
    return token


def _parse_reset(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _parse_window(label: str, data: dict[str, Any] | None) -> UsageWindow | None:
    if not data:
        return None
    utilization = float(data.get("utilization") or 0)
    return UsageWindow(
        label=label,
        utilization=utilization,
        resets_at=_parse_reset(data.get("resets_at")),
    )


def fetch_usage() -> UsageSnapshot:
    fetched_at = datetime.now()
    try:
        token = _read_oauth_token()
        request = urllib.request.Request(
            USAGE_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "anthropic-beta": "oauth-2025-04-20",
            },
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.load(response)

        windows: list[UsageWindow] = []
        for label, key in (
            ("5-hour session", "five_hour"),
            ("7-day all models", "seven_day"),
            ("7-day Sonnet", "seven_day_sonnet"),
            ("7-day Opus", "seven_day_opus"),
        ):
            window = _parse_window(label, payload.get(key))
            if window:
                windows.append(window)

        primary = windows[0].utilization if windows else 0.0
        return UsageSnapshot(
            primary_pct=round(primary),
            windows=windows,
            fetched_at=fetched_at,
        )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return UsageSnapshot(
            primary_pct=0,
            windows=[],
            fetched_at=fetched_at,
            error=f"HTTP {exc.code}: {body[:120]}",
        )
    except Exception as exc:  # noqa: BLE001 - surface any fetch failure in the menu bar
        return UsageSnapshot(
            primary_pct=0,
            windows=[],
            fetched_at=fetched_at,
            error=str(exc),
        )
