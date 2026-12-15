#!/usr/bin/env python3
"""
Folder Selector - command line. Prints a random subfolder of a parent folder (same engine as the app).

    python src/folder_selector.py                      parent = current folder, random depth up to 3
    python src/folder_selector.py "D:\\Movies" --mode fixed --depth 2
    python src/folder_selector.py "D:\\Movies" --mode even --depth 0 --open
    python src/folder_selector.py --update             check GitHub and install the latest version

--depth: the exact depth for --mode fixed, otherwise the maximum depth (0 = no limit).
"""
import argparse, sys
from pathlib import Path

import folder_core as core

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pick a random subfolder.")
    ap.add_argument("root", nargs="?", default=".", help="parent folder (default: current folder)")
    ap.add_argument("--mode", choices=core.MODES, default="random",
                    help="random: random depth up to --depth; fixed: exactly --depth; even: every folder equally likely")
    ap.add_argument("--depth", type=int, default=None, help="fixed: exact depth; random/even: max depth, 0 = no limit")
    ap.add_argument("--hidden", action="store_true", help="include hidden folders")
    ap.add_argument("--open", action="store_true", help="open the picked folder in Explorer / the file manager")
    ap.add_argument("--count", type=int, default=1, help="pick this many times (default 1)")
    ap.add_argument("--update", action="store_true", help="update this copy from GitHub, then exit")
    a = ap.parse_args(argv)

    if a.update:
        import updater
        try:
            info = updater.check()
            print(f"this version:   {info.local_name or updater.describe_local()}\nlatest version: {info.remote_name}")
            if info.up_to_date:
                print("Up to date.")
            elif input("Update now? [y/N] ").strip().lower() == "y":
                print(updater.apply(info))
        except updater.UpdateError as e:
            print(f"Update failed: {e}", file=sys.stderr)
            return 1
        return 0

    depth = a.depth if a.depth is not None else (1 if a.mode == "fixed" else 3)
    opts = core.Options(mode=a.mode, depth=depth, include_hidden=a.hidden)
    for _ in range(max(1, a.count)):
        try:
            r = core.pick(Path(a.root).resolve(), opts)
        except core.PickError as e:
            print(e, file=sys.stderr)
            return 2
        print(r.path)
        if a.open:
            core.open_folder(r.path)
    return 0

if __name__ == "__main__":
    sys.exit(main())
