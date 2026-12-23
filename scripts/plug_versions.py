#!/usr/bin/env python3
"""Per-plug version tags — the source of installable plug versions.

Every released plug version is pinned by a git tag named ``<plug>/<version>``
(e.g. ``redis/1.1.0``) that points at the last commit carrying that version.
``fin plugs install <name> --version=X`` downloads the plug file from that tag
(``raw.githubusercontent.com/.../refs/tags/<plug>/<version>/plugs/<plug>.py``),
and ``scripts/build_catalog.py`` lists each plug's tagged versions in
``catalog.json``.

A tag is immutable: once ``redis/1.1.0`` exists, ``plugs/redis.py`` may only
change together with a version bump. ``check`` enforces that in CI.

Usage:
    python3 scripts/plug_versions.py missing     # "<tag> <sha>" for each untagged current version
    python3 scripts/plug_versions.py backfill    # same, for every version in git history
    python3 scripts/plug_versions.py check       # exit 1 if a plug changed without a version bump

``missing`` and ``backfill`` only print; CI (or a maintainer) creates the tags.
Tags must be present locally (``git fetch --tags``) for accurate results.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGS_DIR = REPO_ROOT / "plugs"

#: Plug versions are plain X.Y.Z.
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
#: The class attribute every plug declares: ``    version = "1.2.3"``.
_VERSION_ATTR_RE = re.compile(r'^\s+version\s*=\s*["\']([^"\']+)["\']', re.M)


def version_key(version: str) -> tuple[int, ...]:
    """Sort key for X.Y.Z versions (numeric, not lexical)."""
    return tuple(int(part) for part in version.split("."))


def tag_name(plug: str, version: str) -> str:
    return f"{plug}/{version}"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def tagged_versions() -> dict[str, set[str]]:
    """Map plug name -> versions that have a ``<plug>/<X.Y.Z>`` tag.

    Returns an empty map outside a git checkout (e.g. an sdist), so the
    catalog then simply lists each plug's current version only.
    """
    try:
        out = _git("tag", "--list", "*/*")
    except (OSError, subprocess.CalledProcessError):
        return {}
    versions: dict[str, set[str]] = {}
    for tag in out.split():
        plug, _, version = tag.rpartition("/")
        if plug and "/" not in plug and _SEMVER_RE.match(version):
            versions.setdefault(plug, set()).add(version)
    return versions


def declared_version(source: str) -> str | None:
    """The ``version = "..."`` a plug source declares, if any."""
    match = _VERSION_ATTR_RE.search(source)
    return match.group(1) if match else None


def current_plugs() -> dict[str, str]:
    """Map plug name (file stem) -> version declared in the working tree."""
    plugs = {}
    for path in sorted(PLUGS_DIR.glob("*.py")):
        version = declared_version(path.read_text(encoding="utf-8"))
        if version:
            plugs[path.stem] = version
    return plugs


def missing_tags() -> list[tuple[str, str]]:
    """``(tag, sha)`` for every current plug version not yet tagged (HEAD)."""
    tagged = tagged_versions()
    head = _git("rev-parse", "HEAD").strip()
    return [
        (tag_name(plug, version), head)
        for plug, version in current_plugs().items()
        if version not in tagged.get(plug, set())
    ]


def backfill_tags() -> list[tuple[str, str]]:
    """``(tag, sha)`` for every untagged version in each plug file's history.

    Each version is pinned to the *newest* commit that still declared it —
    the final state of that version before the next bump.
    """
    tagged = tagged_versions()
    result = []
    for plug in current_plugs():
        rel = f"plugs/{plug}.py"
        seen: set[str] = set()
        for sha in _git("log", "--format=%H", "--", rel).split():
            try:
                source = _git("show", f"{sha}:{rel}")
            except subprocess.CalledProcessError:
                continue  # file deleted in this commit
            version = declared_version(source)
            if not version or not _SEMVER_RE.match(version) or version in seen:
                continue
            seen.add(version)
            if version not in tagged.get(plug, set()):
                result.append((tag_name(plug, version), sha))
    return result


def check() -> list[str]:
    """Problems that would break version immutability; empty when clean."""
    tagged = tagged_versions()
    problems = []
    for plug, version in current_plugs().items():
        if not _SEMVER_RE.match(version):
            problems.append(f"{plug}: version '{version}' is not X.Y.Z")
            continue
        versions = tagged.get(plug, set())
        rel = f"plugs/{plug}.py"
        if version in versions:
            released = _git("show", f"{tag_name(plug, version)}:{rel}")
            if released != (REPO_ROOT / rel).read_text(encoding="utf-8"):
                problems.append(
                    f"{plug}: {rel} changed but its version is still {version}, "
                    f"which is already released (tag {tag_name(plug, version)}) "
                    "— bump the plug's version"
                )
        elif versions and version_key(version) < max(map(version_key, versions)):
            newest = max(versions, key=version_key)
            problems.append(
                f"{plug}: version {version} is lower than the released {newest} "
                "— versions must only increase"
            )
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=("missing", "backfill", "check"))
    args = parser.parse_args()

    if args.action == "check":
        problems = check()
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        if not problems:
            print("plug versions OK.")
        return 1 if problems else 0

    pairs = missing_tags() if args.action == "missing" else backfill_tags()
    for tag, sha in pairs:
        print(f"{tag} {sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
