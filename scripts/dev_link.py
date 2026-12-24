#!/usr/bin/env python3
"""Link this repo's plug folders into Fin's plugs directory for development.

Fin loads plugs from ``~/.fin/plugs`` (it moves with ``FIN_DATA_DIR``), laid
out exactly like this repo: one folder per plug, ``<name>/<name>.py`` plus its
docs ``<name>/README.md``. This script symlinks each plug folder into that
directory, so edits here (code and README) take effect in ``fin`` immediately:

    ~/.fin/plugs/redis -> <repo>/plugs/redis

* A folder link already pointing at this repo's plug folder is left as is;
  links into this repo for plugs that no longer exist here are removed.
* A real folder (an installed registry plug) or a link elsewhere is left
  alone unless ``--force`` replaces it.
* Old flat layout: a ``<name>.py`` link into this repo (what earlier versions
  of this script created) is replaced by the folder link. A real flat
  ``<name>.py`` (an installed plug from an older Fin) blocks the link unless
  ``--force``.
* The old dev setup — ``~/.fin/plugs`` itself a symlink to this repo's
  ``plugs/`` — is replaced by a real directory of per-plug links.

Only links are ever removed from this repo's side: nothing inside the
checkout is touched.

Usage:
    python3 scripts/dev_link.py            # link every plug folder
    python3 scripts/dev_link.py --force    # also replace installed plugs
    python3 scripts/dev_link.py --remove   # remove the links into this repo

Standard library only.
"""

from __future__ import annotations

import argparse
import os
import shutil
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


def _link_target(link: Path) -> Path | None:
    """Where symlink *link* points (resolved), or None if it isn't one."""
    try:
        target = Path(os.readlink(link))
    except OSError:
        return None
    if not target.is_absolute():
        target = link.parent / target
    return target.resolve()


def _points_into_repo(link: Path) -> bool:
    target = _link_target(link)
    return target is not None and target.is_relative_to(
        plug_versions.PLUGS_DIR.resolve()
    )


def _remove_installed(path: Path) -> None:
    """Delete a real (non-link) installed plug folder or file — ``--force`` only."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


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
    if target_dir.resolve().is_relative_to(plug_versions.REPO_ROOT.resolve()):
        raise SystemExit(f"error: {target_dir} is inside this checkout — refusing")
    if remove and not target_dir.is_dir():
        return log
    target_dir.mkdir(parents=True, exist_ok=True)

    wanted = (
        {} if remove else {p.parent.name: p.parent for p in plug_versions.plug_files()}
    )

    # Links into this repo: old flat ``<name>.py`` file links always go (the
    # folder link replaces them), folder links only when the plug is gone.
    for entry in sorted(target_dir.iterdir()):
        if not (entry.is_symlink() and _points_into_repo(entry)):
            continue
        if entry.suffix == ".py":
            entry.unlink()
            log.append(f"removed old flat link {entry.name}")
        elif entry.name not in wanted:
            entry.unlink()
            log.append(f"removed {entry.name}")

    for name, source in wanted.items():
        source = source.resolve()
        link = target_dir / name
        flat = target_dir / f"{name}.py"
        if flat.exists() or flat.is_symlink():
            # Not a link into this repo (those were removed above): an
            # installed plug in the old flat layout, or a link elsewhere.
            if not force:
                log.append(
                    f"skipped {name} ({flat.name} is an installed plug; "
                    "--force replaces it)"
                )
                continue
            _remove_installed(flat)
            log.append(f"removed installed {flat.name}")
        if link.is_symlink():
            if _link_target(link) == source:
                log.append(f"unchanged {name}")
                continue
            if not _points_into_repo(link) and not force:
                log.append(
                    f"skipped {name} (a link to {_link_target(link)}; "
                    "--force replaces it)"
                )
                continue
            link.unlink()
        elif link.exists():
            if not force:
                log.append(f"skipped {name} (an installed plug; --force replaces it)")
                continue
            _remove_installed(link)
        link.symlink_to(source, target_is_directory=True)
        log.append(
            f"linked {name} -> {source.relative_to(plug_versions.REPO_ROOT.resolve())}"
        )
    return log


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace installed plugs (real folders, flat files, foreign links)",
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
