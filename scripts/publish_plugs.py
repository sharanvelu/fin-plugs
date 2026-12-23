#!/usr/bin/env python3
"""Publish plug versions to the Fin plug registry (hosted by the fin-site app).

For every plug folder ``plugs/<name>/`` this uploads the plug's current
version — name, version, type, description, commands, the file
``<name>.py``, and its docs: the folder's ``README.md`` plus the
``manifest.json`` generated from the plug (``plug_manifest.py``) — to the
registry's private API::

    POST {FIN_REGISTRY_URL}/api/v1/plugs/<name>/versions
    Authorization: Basic base64(client_id:client_secret)
    multipart/form-data: version, type, description, commands, sha256, file,
                         docs (README.md), manifest (manifest.json)

Docs are immutable with the version in the registry, like the file: a
changed README needs a new version (``plug_versions.py check`` enforces it on
PRs). A plug folder without a valid README (``docs_problems``: the
registry's own rules) is refused before anything is sent.

Publishing is idempotent: the registry answers ``201`` for a newly published
version and ``200`` when the identical version already exists, so every push
to master can simply publish everything. It answers ``409`` when a released
version's file changed or a version went down (``plug_versions.py check``
rejects both on PRs first, against the registry). Older image lines are published separately, with
``backfill=true``, by ``backfill_plugs.py``.

Plug metadata comes from loading each plug through the real fincli loader,
exactly as ``plug_versions.check_images`` does. Standard library only.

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
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plug_manifest  # noqa: E402
import plug_versions  # noqa: E402

REPO_ROOT = plug_versions.REPO_ROOT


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


#: The README frontmatter: ``---`` / ``key: value`` lines / ``---``.
_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_INLINE_CODE_RE = re.compile(r"(`+)[^`]*?\1")
_HTML_RE = re.compile(r"<[A-Za-z!/][^>\n]*>?")
_MAX_TITLE = 100
_MAX_SUMMARY = 500


def docs_problems(readme: bytes) -> list[str]:
    """Why the registry would refuse a README; empty when it is valid.

    Mirrors fin-site's ``checkDocs``: UTF-8, a frontmatter with ``title``
    (<= 100 chars) and ``summary`` (<= 500), closed code fences, and no raw
    HTML outside code (placeholders like ``<name>`` go in backticks).
    """
    try:
        text = readme.decode("utf-8")
    except UnicodeDecodeError:
        return ["README.md is not valid UTF-8"]
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return ["README.md must start with a --- frontmatter block (title, summary)"]
    data = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip():
            value = value.strip()
            if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
                value = value[1:-1]
            data[key.strip()] = value
    problems = []
    if not data.get("title") or len(data["title"]) > _MAX_TITLE:
        problems.append(
            f"frontmatter title is required, at most {_MAX_TITLE} characters"
        )
    if not data.get("summary") or len(data["summary"]) > _MAX_SUMMARY:
        problems.append(
            f"frontmatter summary is required, at most {_MAX_SUMMARY} characters"
        )
    prose, fence = [], None
    for line in text[match.end() :].splitlines():
        marker = _FENCE_RE.match(line)
        if fence:
            if (
                marker
                and marker.group(1)[0] == fence[0]
                and len(marker.group(1)) >= len(fence)
            ):
                fence = None
            continue
        if marker:
            fence = marker.group(1)
            continue
        prose.append(_INLINE_CODE_RE.sub("", line))
    if fence:
        problems.append("a fenced code block is never closed")
    html = _HTML_RE.search("\n".join(prose))
    if html:
        problems.append(
            f"raw HTML is not allowed (found {html.group(0)[:40]!r}); "
            "wrap placeholders in backticks"
        )
    return problems


def plug_docs(path: Path) -> tuple[bytes, bytes]:
    """The docs published with the plug at ``path``: (README.md, manifest.json).

    Raises SystemExit when the plug folder has no usable README.
    """
    readme_path = path.parent / "README.md"
    rel = (
        readme_path.relative_to(REPO_ROOT)
        if readme_path.is_relative_to(REPO_ROOT)
        else readme_path
    )
    if not readme_path.is_file():
        raise SystemExit(f"error: {rel} is missing — every plug publishes its docs")
    readme = readme_path.read_bytes()
    problems = docs_problems(readme)
    if problems:
        raise SystemExit(f"error: {rel}: {'; '.join(problems)}")
    return readme, plug_manifest.manifest_bytes(path)


def encode_multipart(
    fields: dict[str, str],
    files: list[tuple[str, str, str, bytes]],
) -> tuple[bytes, str]:
    """A multipart/form-data body with ``fields`` and the file parts
    ``(field, filename, content type, content)``."""
    boundary = f"----fin-plugs-{uuid.uuid4().hex}"
    parts = []
    for key, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    for field, filename, content_type, content in files:
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n".encode()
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
    docs: tuple[bytes, bytes] | None = None,
) -> urllib.request.Request:
    """The upload request; ``backfill`` publishes a version below the newest,
    ``docs`` is ``(README.md, manifest.json)`` (see ``plug_docs``)."""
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
    files = [("file", path.name, "text/x-python", content)]
    if docs is not None:
        readme, manifest = docs
        files.append(("docs", "README.md", "text/markdown", readme))
        files.append(("manifest", "manifest.json", "application/json", manifest))
    body, content_type = encode_multipart(fields, files)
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
        with urllib.request.urlopen(
            request, timeout=TIMEOUT, context=plug_versions.ssl_context()
        ) as response:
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

    paths = plug_versions.plug_files()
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
            readme, manifest = plug_docs(path)
            print(
                f"would publish {meta['name']} {meta['version']} ({meta['type']}) "
                f"with docs ({len(readme)} B README, {len(manifest)} B manifest)"
            )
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
                docs=plug_docs(path),
            )
        )
        if not report(label, status, body):
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
