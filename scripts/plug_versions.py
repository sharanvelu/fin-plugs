#!/usr/bin/env python3
"""Plug versions: the versioning scheme, and immutability against the registry.

Every released plug version lives in the Fin plug registry (fin-site), where
it is immutable — file *and* docs (``README.md``). This module holds the
versioning rules and checks a working tree against them before a PR merges.

Versioning scheme:

* An ASSET plug's version **is its image's version**: ``redis:8.12.2-alpine``
  -> ``8.12.2``. Images must be pinned to an exact tag. Non-semver tags map to
  numbers: date releases ``RELEASE.2026-12-07T07-00-00Z`` -> ``2026.12.7``;
  SQL Server ``2025-CU11-GDR1-ubuntu-24.04`` -> ``2025.11.1`` (year.CU.GDR).
* A change to the plug — its code **or its README** — that keeps its image
  adds a revision: ``8.12.2`` -> ``8.12.2-1`` -> ``8.12.2-2``; a new image
  starts plain again.
* APP plugs whose image comes from the project's ``.env`` (laravel, django)
  keep their own semantic versions (``1.0.0``, ``1.1.0``, ...), as do the
  plugs listed in ``IMAGE_RULE_EXEMPT`` (currently minio).

``check`` enforces the scheme (``check_images``) and immutability
(``check_registry``): for each plug's current version it asks the registry's
public API whether that version is published —

* published: the working tree's ``<name>.py`` and ``README.md`` must be
  byte-identical to what was published (sha256 / docs_sha256); otherwise the
  change needs a new version;
* not published: the version must be above the plug's latest (a brand-new
  plug is fine). Older lines are published separately by ``backfill_plugs.py``.

Usage:
    python3 scripts/plug_versions.py check             # scheme + registry
    python3 scripts/plug_versions.py check --offline   # scheme only

``FIN_REGISTRY_URL`` overrides the registry (default ``https://fin.sharan.dev``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGS_DIR = REPO_ROOT / "plugs"

#: The public registry the immutability check reads.
DEFAULT_REGISTRY_URL = "https://fin.sharan.dev"
#: Network timeout per registry request, seconds.
TIMEOUT = 30

#: A plug version: dotted numbers, optionally a ``-<revision>`` (``8.12.2-1``).
_VERSION_RE = re.compile(r"^\d+(\.\d+)*(-[1-9]\d*)?$")
#: The class attribute every plug declares: ``    version = "1.2.3"``.
_VERSION_ATTR_RE = re.compile(r'^\s+version\s*=\s*["\']([^"\']+)["\']', re.M)


# --------------------------------------------------------------------------- #
# layout: plugs/<name>/<name>.py + plugs/<name>/README.md
# --------------------------------------------------------------------------- #
def plug_file(name: str) -> Path:
    """The plug source of ``name``: ``plugs/<name>/<name>.py``."""
    return PLUGS_DIR / name / f"{name}.py"


def plug_readme(name: str) -> Path:
    """The docs of ``name``: ``plugs/<name>/README.md``."""
    return PLUGS_DIR / name / "README.md"


def plug_files() -> list[Path]:
    """Every plug source, sorted by name (folders without ``<name>.py`` skipped)."""
    if not PLUGS_DIR.is_dir():
        return []
    return [
        folder / f"{folder.name}.py"
        for folder in sorted(PLUGS_DIR.iterdir())
        if folder.is_dir()
        and not folder.name.startswith((".", "_"))
        and (folder / f"{folder.name}.py").is_file()
    ]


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


def declared_version(source: str) -> str | None:
    """The ``version = "..."`` a plug source declares, if any."""
    match = _VERSION_ATTR_RE.search(source)
    return match.group(1) if match else None


def current_plugs() -> dict[str, str]:
    """Map plug name (folder) -> version declared in the working tree."""
    plugs = {}
    for path in plug_files():
        version = declared_version(path.read_text(encoding="utf-8"))
        if version:
            plugs[path.stem] = version
    return plugs


def check(offline: bool = False) -> list[str]:
    """All versioning problems (scheme + immutability); empty when clean."""
    return check_images() + ([] if offline else check_registry())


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
    for path in plug_files():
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


# --------------------------------------------------------------------------- #
# immutability against the registry
# --------------------------------------------------------------------------- #
def sha256_file(path: Path) -> str | None:
    """The sha256 of ``path``, or None if it does not exist."""
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


#: ``fetch(url) -> (status, json body or None)``; injectable for tests.
Fetch = Callable[[str], tuple[int, dict | None]]


def ssl_context() -> ssl.SSLContext:
    """fincli's TLS context: the OS trust store plus ``~/.fin/certs``.

    Behind a TLS-inspecting proxy (Zscaler, …) the proxy's root CA is in the
    OS store, not Python's bundle — the same reason the fin CLI uses it.
    Falls back to Python's defaults when fincli is not importable.
    """
    try:
        from fincli.core.tls import ssl_context as fin_ssl_context
    except ImportError:
        return ssl.create_default_context()
    return fin_ssl_context()


def http_fetch(url: str) -> tuple[int, dict | None]:
    """GET ``url`` as JSON; ``(status, body)``. Network failures raise OSError."""
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(
            request, timeout=TIMEOUT, context=ssl_context()
        ) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read() or b"null")
        except ValueError:
            body = None
        return exc.code, body


def registry_url() -> str:
    return (os.environ.get("FIN_REGISTRY_URL") or DEFAULT_REGISTRY_URL).rstrip("/")


def _quote(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def check_registry(fetch: Fetch = http_fetch) -> list[str]:
    """Problems that would break registry immutability; empty when clean."""
    base = registry_url()
    problems = []
    for plug, version in current_plugs().items():
        if not _VERSION_RE.match(version):
            problems.append(
                f"{plug}: version '{version}' is not a plug version "
                "(dotted numbers, optional -N revision, e.g. 8.12.2 or 8.12.2-1)"
            )
            continue
        try:
            problems.extend(_check_one(base, plug, version, fetch))
        except OSError as exc:
            problems.append(
                f"{plug}: could not reach the registry at {base} ({exc}); "
                "rerun, or use --offline to skip the registry check locally"
            )
    return problems


def _check_one(base: str, plug: str, version: str, fetch: Fetch) -> list[str]:
    status, body = fetch(
        f"{base}/api/v1/plugs/{_quote(plug)}/versions/{_quote(version)}"
    )
    rel = f"plugs/{plug}"
    if status == 200 and body:
        problems = []
        if sha256_file(plug_file(plug)) != body.get("sha256"):
            problems.append(
                f"{plug}: {rel}/{plug}.py changed but {version} is already "
                "published — release it as a new version (a -N revision if the "
                "image is unchanged)"
            )
        published_docs = body.get("docs_sha256")
        local_docs = sha256_file(plug_readme(plug))
        if published_docs is None and local_docs is not None:
            problems.append(
                f"{plug}: {version} was published without docs — release a new "
                "version to publish its README.md"
            )
        elif published_docs != local_docs:
            problems.append(
                f"{plug}: {rel}/README.md changed but {version} is already "
                "published (docs are immutable with the version) — release a new "
                "version (a -N revision if the image is unchanged)"
            )
        return problems
    if status != 404:
        raise OSError(f"HTTP {status} for {plug} {version}")

    status, body = fetch(f"{base}/api/v1/plugs/{_quote(plug)}/versions")
    if status == 404:
        return []  # a new plug, or one without an installable version yet
    if status != 200 or not body:
        raise OSError(f"HTTP {status} listing {plug} versions")
    latest = body.get("latest_version")
    if latest and version_key(version) < version_key(latest):
        return [
            f"{plug}: version {version} is lower than the published {latest} "
            "— versions must only increase (older lines go through backfill_plugs.py)"
        ]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=("check",))
    parser.add_argument(
        "--offline", action="store_true", help="skip the registry immutability check"
    )
    args = parser.parse_args(argv)

    problems = check(offline=args.offline)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if not problems:
        print("plug versions OK.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
