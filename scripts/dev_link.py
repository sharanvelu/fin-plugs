#!/usr/bin/env python3
"""Link this repo's plugs into Fin's plugs directory for development.

Fin loads plugs as flat ``<name>.py`` files from ``~/.fin/plugs`` (it moves
with ``FIN_DATA_DIR``), while this repo keeps one folder per plug
(``plugs/<name>/<name>.py`` + ``README.md``). This script symlinks each plug
file into that directory, so edits here take effect in ``fin`` immediately:

    ~/.fin/plugs/redis.py -> <repo>/plugs/redis/redis.py

* A link that already points into this repo is refreshed; links to plugs
  that no longer exist here are removed.
* A real file (an installed registry plug) is left alone unless ``--force``.
* The old dev setup — ``~/.fin/plugs`` itself a symlink to this repo's
  ``plugs/`` — is replaced by a real directory of per-plug links.

Usage:
    python3 scripts/dev_link.py            # link every plug
    python3 scripts/dev_link.py --force    # also replace installed plug files
    python3 scripts/dev_link.py --remove   # remove the links into this repo

Standard library only.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plug_versions  # noqa: E402


def fin_plugs_dir() -> Path:
    """Fin's plugs directory: ``$FIN_DATA_DIR/plugs``, default ``~/.fin/plugs``."""
    data_dir = os.environ.get("FIN_DATA_DIR")
    return (
        Path(data_dir).expanduser() / "plugs"
        if data_dir
        else Path.home() / ".fin" / "plugs"
    )


def _points_into_repo(link: Path) -> bool:
    try:
        target = Path(os.readlink(link))
    except OSError:
        return False
    if not target.is_absolute():
        target = link.parent / target
    return target.resolve().is_relative_to(plug_versions.PLUGS_DIR.resolve())


def link_all(
    target_dir: Path, *, force: bool = False, remove: bool = False
) -> list[str]:
    """Create (or with ``remove`` delete) the links; returns what was done."""
    log: list[str] = []
    repo_plugs = plug_versions.PLUGS_DIR.resolve()

    if target_dir.is_symlink():
        if target_dir.resolve() != repo_plugs:
            raise SystemExit(
                f"error: {target_dir} is a symlink to {target_dir.resolve()}, "
                "not to this repo — move it aside and rerun"
            )
        target_dir.unlink()
        log.append(f"replaced the old {target_dir} -> {repo_plugs} symlink")
    if remove and not target_dir.is_dir():
        return log
    target_dir.mkdir(parents=True, exist_ok=True)

    wanted = {} if remove else {p.stem: p for p in plug_versions.plug_files()}
    for entry in sorted(target_dir.iterdir()):
        if entry.is_symlink() and _points_into_repo(entry) and entry.stem not in wanted:
            entry.unlink()
            log.append(f"removed {entry.name}")

    for name, source in wanted.items():
        link = target_dir / f"{name}.py"
        if link.is_symlink():
            link.unlink()
        elif link.exists():
            if not force:
                log.append(
                    f"skipped {link.name} (an installed plug; --force replaces it)"
                )
                continue
            link.unlink()
        link.symlink_to(source.resolve())
        log.append(
            f"linked {link.name} -> {source.relative_to(plug_versions.REPO_ROOT)}"
        )
    return log


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--force", action="store_true", help="replace installed plug files"
    )
    parser.add_argument(
        "--remove", action="store_true", help="remove the links into this repo"
    )
    args = parser.parse_args(argv)
    target = fin_plugs_dir()
    for line in link_all(target, force=args.force, remove=args.remove):
        print(line)
    print(f"done: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
