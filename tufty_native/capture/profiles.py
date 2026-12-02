"""Game profiles for Tufty Cast: one saved set of settings per game.

profiles.json (next to this file, not committed) holds your profiles; until
it exists, profiles.example.json is the starting point.  Saving always
writes profiles.json.

A profile:
  name        shown in the picker
  source      "screen1", "screen2", ... or "window:<part of the window title>"
  match       part of a window title that selects this profile automatically
  mode        "fit" (letterbox) or "fill" (crop to 4:3)
  keys        badge button -> key name, for A B C UP DOWN
  focus_only  send keys only while the captured window is in front
  fps         capture and frame-rate cap
  grab_width  capture width before the final scaling to 160 (bigger = sharper, slower)
  backend     "auto", "dxgi" or "gdi"
  window      frames in flight to the badge: 1 = lowest delay, 2 = smoother
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
USER_FILE = os.path.join(HERE, "profiles.json")
EXAMPLE_FILE = os.path.join(HERE, "profiles.example.json")

DEFAULT = {
    "name": "Default", "source": "screen1", "match": "", "mode": "fit",
    "keys": {"A": "left", "B": "space", "C": "right", "UP": "up", "DOWN": "down"},
    "focus_only": True, "fps": 60, "grab_width": 320, "backend": "auto", "window": 2,
}


def normalise(profile):
    out = dict(DEFAULT)
    out.update(profile)
    keys = dict(DEFAULT["keys"])
    keys.update(profile.get("keys") or {})
    out["keys"] = keys
    out["fps"] = max(5, min(60, int(out["fps"])))
    out["window"] = 1 if int(out["window"]) <= 1 else 2
    out["grab_width"] = max(160, min(1280, int(out["grab_width"])))
    return out


def load():
    path = USER_FILE if os.path.exists(USER_FILE) else EXAMPLE_FILE
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = []
    profiles = [normalise(p) for p in data if p.get("name")]
    return profiles or [normalise(DEFAULT)]


def save(profiles):
    with open(USER_FILE, "w", encoding="utf-8") as f:
        json.dump(profiles, f, indent=2)


def find(profiles, name):
    for p in profiles:
        if p["name"].lower() == name.lower():
            return p
    return None


def for_title(profiles, title):
    """The profile whose `match` appears in a window title, if any."""
    t = title.lower()
    for p in profiles:
        if p.get("match") and p["match"].lower() in t:
            return p
    return None
