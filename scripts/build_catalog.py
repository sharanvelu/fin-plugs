#!/usr/bin/env python3
"""Generate catalog.json — the machine-readable index of every plug.

``fin plugs search`` reads the catalog published on GitHub Releases (an
incremental version per master build, plus the rolling ``latest`` whose asset
is always replaced), so the file must always match the plugs on disk. CI
publishes it on every push to master and rejects PRs where the committed copy
drifts; never hand-edit. The latest plug *files* are served from the master
branch (``files_base_url``); every released version is also pinned by a
``<plug>/<version>`` git tag (see ``scripts/plug_versions.py``), downloadable
from ``version_files_base_url``.

Every ``plugs/<name>.py`` is loaded through the real fincli loader and
described as::

    {"name", "type", "version", "versions", "description", "commands", "file"}

``version`` is the current (latest) version; ``versions`` lists every
installable version, newest first: the tagged versions plus the current one
(which CI tags when it reaches master, so a PR releasing a version already lists
it). Tags must be present locally — run ``git fetch --tags`` first.

Output is deterministic — plugs sorted by name, stable key order, 2-space
indent, trailing newline, no timestamps — so regeneration is a no-op when
nothing changed.

Usage:
    python3 scripts/build_catalog.py           # rewrite catalog.json
    python3 scripts/build_catalog.py --check   # exit 1 if catalog.json is stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plug_versions import tagged_versions  # noqa: E402
from plug_versions import version_key  # noqa: E402

try:  # flat-layout fincli (fin-v2 in development)
    from fincli.plugs.loader import load_plug_file as _loader_load
except ImportError:  # released fincli: legacy dir loader with a type argument
    from fincli.plugs.base import PlugType
    from fincli.plugs.loader import load_plug_dir as _legacy_load

    def _loader_load(py):
        # The PlugType argument is a placeholder; the catalog entry records
        # the declared instance.plug_type.
        return _legacy_load(py.with_suffix(""), PlugType.APP)


REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGS_DIR = REPO_ROOT / "plugs"
CATALOG = REPO_ROOT / "catalog.json"

#: 2 added per-plug ``versions`` and ``version_files_base_url``; readers that
#: only know schema 1 keep working (every schema-1 key is unchanged).
SCHEMA_VERSION = 2

#: Where each entry's ``file`` path resolves from. Installs always fetch plug
#: files from the master branch, no matter which catalog release is read.
FILES_BASE_URL = "https://raw.githubusercontent.com/sharanvelu/fin-plugs/master"

#: Base for a specific version's files: ``{name}`` and ``{version}`` are filled
#: in, then the entry's ``file`` is appended (the ``<plug>/<version>`` tag).
VERSION_FILES_BASE_URL = (
    "https://raw.githubusercontent.com/sharanvelu/fin-plugs/refs/tags/{name}/{version}"
)


def build_catalog() -> str:
    """Return the catalog JSON document for the plugs currently on disk."""
    tagged = tagged_versions()
    entries = []
    for path in sorted(PLUGS_DIR.glob("*.py")):
        lp = _loader_load(path)
        if lp is None:
            sys.exit(
                f"error: {path.relative_to(REPO_ROOT)} failed to load — "
                "fix the plug (see loader warning above) and rerun"
            )
        inst = lp.instance
        entries.append(
            {
                "name": inst.name,
                "type": inst.plug_type.value,
                "version": inst.version,
                "versions": sorted(
                    tagged.get(inst.name, set()) | {inst.version},
                    key=version_key,
                    reverse=True,
                ),
                "description": inst.description,
                "commands": sorted(inst.commands()),
                "file": f"plugs/{path.name}",
            }
        )
    document = {
        "schema_version": SCHEMA_VERSION,
        "files_base_url": FILES_BASE_URL,
        "version_files_base_url": VERSION_FILES_BASE_URL,
        "plugs": entries,
    }
    return json.dumps(document, indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="don't write; exit 1 if the committed catalog.json is stale",
    )
    args = parser.parse_args()

    generated = build_catalog()
    committed = CATALOG.read_text(encoding="utf-8") if CATALOG.exists() else None

    if args.check:
        if committed != generated:
            print(
                "catalog.json is out of date — regenerate it with "
                "`python3 scripts/build_catalog.py` and commit the result "
                "(run `git fetch --tags` first so every plug version is listed).",
                file=sys.stderr,
            )
            return 1
        print("catalog.json is up to date.")
        return 0

    if committed == generated:
        print("catalog.json already up to date.")
        return 0
    CATALOG.write_text(generated, encoding="utf-8")
    print(
        f"wrote {CATALOG.relative_to(REPO_ROOT)} "
        f"({len(json.loads(generated)['plugs'])} plugs)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
