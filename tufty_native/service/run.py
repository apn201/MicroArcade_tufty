#!/usr/bin/env python3
"""Run the standalone Tufty-native Micro Arcade service.

    python tufty_native/service/run.py --source kiosk

The PC game engines and library format are shared with the established
service, but this launcher speaks only the native Tufty TCP protocol: PNG8
frames to a v2 badge app, raw tiles to a v1 one.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "service"))

from microstream.exodos import Collection
from microstream.profiles import DoomProfile, KeymapProfile
from microstream.sources.doom import DoomSource
from microstream.sources.kiosk import KioskSource
from native_arcade import NativeArcadeServer


def load_kiosk(path, exodos_root, reel):
    with open(path, "r", encoding="utf-8") as handle:
        library = json.load(handle)
    base = os.path.dirname(os.path.abspath(path))
    exodos = Collection(exodos_root or (library.get("exodos") or {}).get("root") or "")
    prefer_in_place = (library.get("exodos") or {}).get("prefer") == "in_place"
    max_mb = int((library.get("exodos") or {}).get("max_mb", 700))
    playable = []
    for entry in library.get("games", []):
        game = dict(entry)
        if game.get("engine") == "jsdos":
            bundle = game.get("bundle_path") or game.get("bundle") or ""
            if bundle and not os.path.isabs(bundle):
                local = os.path.join(base, bundle)
                if not os.path.exists(local):
                    local = os.path.join(ROOT, "server", "jsdos", bundle)
            else:
                local = bundle
            in_place = game.get("exodos") and exodos.has(game["exodos"]) and (
                prefer_in_place or not local or not os.path.exists(local))
            if in_place:
                if os.path.getsize(exodos.zip_path(game["exodos"])) / 1e6 > max_mb:
                    print("library: skipping %s (over %d MB)" % (game.get("id"), max_mb))
                    continue
                game["exodos_root"] = exodos.root
            elif not local or not os.path.exists(local):
                print("library: skipping %s (no bundle)" % game.get("id"))
                continue
            else:
                game["bundle_path"] = local
        elif game.get("engine") == "video":
            name = game.get("file", "")
            local = name if os.path.isabs(name) else os.path.join(base, name)
            if not name or not os.path.exists(local):
                print("library: skipping %s (no video file)" % game.get("id"))
                continue
            game["file_path"] = local
        playable.append(game)
    if not playable:
        raise RuntimeError("no playable games in %s" % path)
    print("library: %s (%d of %d playable)" % (
        os.path.basename(path), len(playable), len(library.get("games", []))))
    controls = {"tilt": False}
    return KioskSource(playable, width=160, height=120, tilt_kw=controls,
                       title=library.get("title", "MICRO ARCADE"),
                       settings={key: library[key] for key in ("kiosk", "reel") if key in library},
                       reel=reel), DoomProfile(auto_use=True, **controls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("kiosk", "doom", "test"), default="kiosk")
    parser.add_argument("--library", default="")
    parser.add_argument("--exodos-root", default=os.environ.get("EXODOS_ROOT", ""))
    parser.add_argument("--reel", action="store_true")
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=20002)
    parser.add_argument("--fps", type=int, default=60,
                        help="frame rate cap; a v2 badge decodes ~53 fps at 160x120")
    parser.add_argument("--tile", type=int, default=20)
    parser.add_argument("--window", type=int, default=2)
    parser.add_argument("--keyframe-ms", type=int, default=2500)
    parser.add_argument("--wad", default=os.path.join(ROOT, "server", "doom1.wad"))
    parser.add_argument("--warp", default="1 1")
    args = parser.parse_args()
    if args.tile < 1 or 160 % args.tile or 120 % args.tile:
        parser.error("--tile must divide both 160 and 120")
    if args.window < 1 or args.window > 2:
        parser.error("--window must be 1 or 2")

    if args.source == "kiosk":
        library = args.library
        if not library:
            for name in ("games.json", "games.example.json"):
                candidate = os.path.join(ROOT, "kiosk", name)
                if os.path.exists(candidate):
                    library = candidate
                    break
        if not library:
            parser.error("no game library found")
        source, profile = load_kiosk(library, args.exodos_root, args.reel)
    elif args.source == "doom":
        source = DoomSource(wad=args.wad, warp=args.warp)
        profile = DoomProfile(auto_use=True, tilt=False)
    else:
        from microstream.sources.test import TestSource
        source = TestSource(width=160, height=120)
        profile = DoomProfile(auto_use=False, tilt=False)

    source.start()
    server = NativeArcadeServer(source, profile, host=args.bind, port=args.port,
                                fps=args.fps, keyframe_ms=args.keyframe_ms,
                                window=args.window, tile=args.tile)
    try:
        server.run()
    except KeyboardInterrupt:
        print("\nshutting down")
    finally:
        server.close()
        source.stop()


if __name__ == "__main__":
    main()
