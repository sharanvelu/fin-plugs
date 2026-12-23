#!/usr/bin/env python3
"""Per-plug version tags — the source of installable plug versions.

Every released plug version is pinned by a git tag named ``<plug>/<version>``
(e.g. ``redis/8.12.2``) that points at the commit that released it.
``fin plugs install <name> --version=X`` downloads the plug file from that tag
(``raw.githubusercontent.com/.../refs/tags/<plug>/<version>/plugs/<plug>.py``),
and ``scripts/build_catalog.py`` lists each plug's tagged versions in
``catalog.json``.

Versioning scheme:

* An ASSET plug's version **is its image's version**: ``redis:8.12.2-alpine``
  -> ``8.12.2``. Images must be pinned to an exact tag. Non-semver tags map to
  numbers: date releases ``RELEASE.2026-12-07T07-00-00Z`` -> ``2026.12.7``;
  SQL Server ``2025-CU11-GDR1-ubuntu-24.04`` -> ``2025.11.1`` (year.CU.GDR).
* A change to the plug that keeps its image adds a revision:
  ``8.12.2`` -> ``8.12.2-1`` -> ``8.12.2-2``; a new image starts plain again.
* APP plugs whose image comes from the project's ``.env`` (laravel, django)
  keep their own semantic versions (``1.0.0``, ``1.1.0``, ...), as do the
  plugs listed in ``IMAGE_RULE_EXEMPT`` (currently minio).

A tag is immutable: once ``redis/8.12.2`` exists, ``plugs/redis.py`` may only
change together with a new version. ``check`` enforces both rules in CI.

Usage:
    python3 scripts/plug_versions.py missing     # "<tag> <sha>" for each untagged current version
    python3 scripts/plug_versions.py check       # exit 1 on a scheme or immutability violation

``missing`` only prints; CI creates the tags. Tags must be present locally
(``git fetch --tags``) for accurate results.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGS_DIR = REPO_ROOT / "plugs"

#: A plug version: dotted numbers, optionally a ``-<revision>`` (``8.12.2-1``).
_VERSION_RE = re.compile(r"^\d+(\.\d+)*(-[1-9]\d*)?$")
#: The class attribute every plug declares: ``    version = "1.2.3"``.
_VERSION_ATTR_RE = re.compile(r'^\s+version\s*=\s*["\']([^"\']+)["\']', re.M)


def version_key(version: str) -> tuple[tuple[int, ...], int]:
    """Sort key: numeric base, then revision (``8.12.2`` < ``8.12.2-1`` < ``8.12.3``)."""
    base, _, revision = version.partition("-")
    return tuple(int(part) for part in base.split(".")), int(revision or 0)


def base_version(version: str) -> str:
    """The version without its revision: ``8.12.2-1`` -> ``8.12.2``."""
    return version.partition("-")[0]


def image_version(image: str) -> str | None:
    """The version an image reference pins, or None if it is not pinned.

    ``redis:8.12.2-alpine`` -> ``8.12.2``; ``getmeili/meilisearch:v1.60.2`` ->
    ``1.60.2``; ``...:RELEASE.2026-12-07T07-00-00Z`` -> ``2026.12.7``;
    ``mcr.microsoft.com/mssql/server:2025-CU11-GDR1-ubuntu-24.04`` ->
    ``2025.11.1``. Untagged, ``latest`` and major-only (``redis:8``) references
    are not exact pins.
    """
    name = image.rsplit("/", 1)[-1]
    if ":" not in name:
        return None
    tag = name.split(":", 1)[1]
    release = re.match(r"^RELEASE\.(\d{4})-(\d{2})-(\d{2})T", tag)
    if release:
        return ".".join(str(int(part)) for part in release.groups())
    cumulative = re.match(r"^(\d{4})-CU(\d+)(?:-GDR(\d+))?-", tag)
    if cumulative:
        year, cu, gdr = cumulative.groups()
        return f"{year}.{int(cu)}.{int(gdr or 0)}"
    numeric = re.match(r"^v?(\d+(?:\.\d+)+)(?:-|$)", tag)
    return numeric.group(1) if numeric else None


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
        if plug and "/" not in plug and _VERSION_RE.match(version):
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


def check() -> list[str]:
    """All versioning problems (scheme + immutability); empty when clean."""
    return check_images() + check_tags()


#: ASSET plugs exempt from the image-version rule, with the reason. Keep this
#: short-lived: an exempt plug's image can change under the same version.
IMAGE_RULE_EXEMPT = {
    "minio": (
        "MinIO stopped publishing public images (quay.io/minio/minio needs a "
        "login, Docker Hub's minio/minio is gone), so there is no exact tag to "
        "pin; silo is the maintained fork"
    ),
}


def check_images() -> list[str]:
    """ASSET plugs must pin an exact image and carry its version.

    Loads every plug through fincli's loader (imported lazily, so the tag
    helpers above work without fincli installed).
    """
    from fincli.core.env import ProjectEnv
    from fincli.plugs.base import PlugType
    from fincli.plugs.loader import load_plug_file

    env = ProjectEnv(cwd=REPO_ROOT, values={})  # ASSET specs ignore project values

    problems = []
    for path in sorted(PLUGS_DIR.glob("*.py")):
        lp = load_plug_file(path)
        if lp is None:
            problems.append(f"{path.stem}: failed to load (see warning above)")
            continue
        plug = lp.instance
        if plug.plug_type != PlugType.ASSET:
            continue  # APP plugs' images come from the project's .env
        if plug.name in IMAGE_RULE_EXEMPT:
            continue
        version = str(plug.version)
        for spec in plug.asset_specs(env):
            pinned = image_version(spec.image)
            if pinned is None:
                problems.append(
                    f"{plug.name}: image '{spec.image}' is not pinned to an "
                    "exact version — use a full tag (e.g. redis:8.12.2-alpine)"
                )
            elif base_version(version) != pinned:
                problems.append(
                    f"{plug.name}: version {version} does not match its image "
                    f"'{spec.image}' — it must be {pinned} (or {pinned}-N for a "
                    "plug-only change)"
                )
    return problems


def check_tags() -> list[str]:
    """Problems that would break version immutability; empty when clean."""
    tagged = tagged_versions()
    problems = []
    for plug, version in current_plugs().items():
        if not _VERSION_RE.match(version):
            problems.append(
                f"{plug}: version '{version}' is not a plug version "
                "(dotted numbers, optional -N revision, e.g. 8.12.2 or 8.12.2-1)"
            )
            continue
        versions = tagged.get(plug, set())
        rel = f"plugs/{plug}.py"
        if version in versions:
            released = _git("show", f"{tag_name(plug, version)}:{rel}")
            if released != (REPO_ROOT / rel).read_text(encoding="utf-8"):
                problems.append(
                    f"{plug}: {rel} changed but its version is still {version}, "
                    f"which is already released (tag {tag_name(plug, version)}) "
                    "— release it as a new version (a -N revision if the image is unchanged)"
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
    parser.add_argument("action", choices=("missing", "check"))
    args = parser.parse_args()

    if args.action == "check":
        problems = check()
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        if not problems:
            print("plug versions OK.")
        return 1 if problems else 0

    for tag, sha in missing_tags():
        print(f"{tag} {sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
