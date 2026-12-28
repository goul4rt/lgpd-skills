"""Faz o papel do SDK de um analytics de terceiro. É falso: nada sai da máquina."""

import json


def identify(user_id: int, traits: dict[str, str]) -> None:
    _send("identify", {"userId": user_id, "traits": traits})


def track(user_id: int, event: str) -> None:
    _send("track", {"userId": user_id, "event": event})


def _send(path: str, payload: dict) -> None:
    print(f"POST https://api.analytics.example/v1/{path} {json.dumps(payload)}")
