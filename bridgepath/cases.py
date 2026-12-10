"""List and delete saved case stores: python -m bridgepath.cases list|delete|purge."""

import argparse
import re
import time
from datetime import datetime
from pathlib import Path

from bridgepath.config import case_data_dir
from bridgepath.store import delete_case_store


def _stores(data_dir: Path) -> list[Path]:
    if not data_dir.is_dir():
        return []
    return sorted(path for path in data_dir.iterdir()
                  if not path.is_symlink() and (path / "manifest.json").is_file())


def _stats(store: Path) -> tuple[int, float]:
    files = [store, *(path for path in store.rglob("*") if path.is_file())]
    return (sum(path.stat().st_size for path in files[1:]),
            max(path.stat().st_mtime for path in files))


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m bridgepath.cases",
                                     description="Manage saved cases in BRIDGEPATH_DATA_DIR.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show ID, size and last change")
    commands.add_parser("delete", help="delete one case").add_argument("case_id")
    commands.add_parser("purge", help="delete cases not changed for N days").add_argument(
        "--older-than", type=float, required=True, metavar="DAYS")
    args = parser.parse_args()
    data_dir = case_data_dir()

    if args.command == "list":
        for store in _stores(data_dir):
            size, mtime = _stats(store)
            changed = datetime.fromtimestamp(mtime).isoformat(" ", "minutes")
            print(f"{store.name}  {size / 1024:8.0f} KiB  {changed}")
    elif args.command == "delete":
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", args.case_id):
            parser.error("invalid case ID")
        store = data_dir / args.case_id
        if store not in _stores(data_dir):
            parser.error(f"case not found: {args.case_id}")
        delete_case_store(store)
        print(f"deleted {args.case_id}")
    else:
        cutoff = time.time() - args.older_than * 86400
        for store in _stores(data_dir):
            if _stats(store)[1] < cutoff:
                delete_case_store(store)
                print(f"deleted {store.name}")


if __name__ == "__main__":
    main()
