#!/usr/bin/env python3
"""Publish plug versions to the Fin plug registry (hosted by the fin-site app).

For every ``plugs/<name>.py`` this uploads the plug's current version —
name, version, type, description, commands and the file itself — to the
registry's private API::

    POST {FIN_REGISTRY_URL}/api/v1/plugs/<name>/versions
    Authorization: Basic base64(client_id:client_secret)
    multipart/form-data: version, type, description, commands, sha256, file

Publishing is idempotent: the registry answers ``201`` for a newly published
version and ``200`` when the identical version already exists, so every push
to master can simply publish everything. It answers ``409`` when a released
version's file changed or a version went down (``plug_versions.py check``
rejects both on PRs first). Older image lines are published separately, with
``backfill=true``, by ``backfill_plugs.py``.

Plug metadata comes from loading each plug through the real fincli loader,
exactly as ``build_catalog.py`` does. Standard library only.

Usage:
    FIN_REGISTRY_URL=https://… FIN_REGISTRY_CLIENT_ID=… FIN_REGISTRY_CLIENT_SECRET=… \\
        python3 scripts/publish_plugs.py [--dry-run] [name ...]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGS_DIR = REPO_ROOT / "plugs"

#: Network timeout per upload, seconds.
TIMEOUT = 60


def plug_metadata(path: Path) -> dict:
    """Name, version, type, description and commands of one plug file."""
    from fincli.plugs.loader import load_plug_file

    lp = load_plug_file(path)
    if lp is None:
        raise SystemExit(
            f"error: {path.relative_to(REPO_ROOT)} failed to load — "
            "fix the plug (see loader warning above) and rerun"
        )
    inst = lp.instance
    return {
        "name": inst.name,
        "version": str(inst.version),
        "type": inst.plug_type.value,
        "description": inst.description,
        "commands": sorted(inst.commands()),
    }


def encode_multipart(
    fields: dict[str, str], filename: str, content: bytes
) -> tuple[bytes, str]:
    """A multipart/form-data body with ``fields`` and one ``file`` part."""
    boundary = f"----fin-plugs-{uuid.uuid4().hex}"
    parts = []
    for key, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: text/x-python\r\n\r\n".encode()
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def build_request(
    base_url: str,
    client_id: str,
    client_secret: str,
    path: Path,
    meta: dict,
    *,
    backfill: bool = False,
) -> urllib.request.Request:
    """The upload request; ``backfill`` publishes a version below the newest."""
    content = path.read_bytes()
    fields = {
        "version": meta["version"],
        "type": meta["type"],
        "description": meta["description"],
        "commands": json.dumps(meta["commands"]),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    if backfill:
        fields["backfill"] = "true"
    body, content_type = encode_multipart(fields, path.name, content)
    token = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    return urllib.request.Request(
        f"{base_url.rstrip('/')}/api/v1/plugs/{meta['name']}/versions",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Basic {token}",
            "Content-Type": content_type,
            "Accept": "application/json",
            "User-Agent": "fin-plugs-publisher",
        },
    )


def publish(request: urllib.request.Request) -> tuple[int, dict]:
    """Send one upload; return (status, JSON body) for success and API errors."""
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read() or b"{}")
        except ValueError:
            body = {}
        return exc.code, body


def report(label: str, status: int, body: dict) -> bool:
    """Print one upload's outcome; True when it succeeded (201 or 200)."""
    if status == 201:
        print(f"published {label}")
        return True
    if status == 200:
        print(f"unchanged {label}")
        return True
    error = body.get("error", {}) if isinstance(body, dict) else {}
    detail = error.get("message", "no details")
    if error.get("details"):
        detail += f" {json.dumps(error['details'])}"
    print(f"error: {label}: HTTP {status}: {detail}", file=sys.stderr)
    return False


def registry_env() -> dict[str, str] | None:
    """The registry URL and client credentials, or None (reported) if unset."""
    env = {
        key: os.environ.get(key, "")
        for key in (
            "FIN_REGISTRY_URL",
            "FIN_REGISTRY_CLIENT_ID",
            "FIN_REGISTRY_CLIENT_SECRET",
        )
    }
    unset = [key for key, value in env.items() if not value]
    if unset:
        print(f"error: set {', '.join(unset)}", file=sys.stderr)
        return None
    return env


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("names", nargs="*", help="only these plugs (default: all)")
    parser.add_argument(
        "--dry-run", action="store_true", help="print what would be published"
    )
    args = parser.parse_args(argv)

    paths = sorted(PLUGS_DIR.glob("*.py"))
    if args.names:
        wanted = set(args.names)
        paths = [p for p in paths if p.stem in wanted]
        missing = wanted - {p.stem for p in paths}
        if missing:
            print(
                f"error: no such plug(s): {', '.join(sorted(missing))}", file=sys.stderr
            )
            return 1

    if args.dry_run:
        for path in paths:
            meta = plug_metadata(path)
            print(f"would publish {meta['name']} {meta['version']} ({meta['type']})")
        return 0

    env = registry_env()
    if env is None:
        return 1

    failures = 0
    for path in paths:
        meta = plug_metadata(path)
        label = f"{meta['name']} {meta['version']}"
        status, body = publish(
            build_request(
                env["FIN_REGISTRY_URL"],
                env["FIN_REGISTRY_CLIENT_ID"],
                env["FIN_REGISTRY_CLIENT_SECRET"],
                path,
                meta,
            )
        )
        if not report(label, status, body):
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
