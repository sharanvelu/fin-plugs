---
title: Silo
summary: Shared Silo (MinIO fork) S3-compatible object storage container.
---

## Overview

[Silo](https://silo.pgsty.com) is the Pigsty community's fork of MinIO: an
S3-compatible object store that keeps MinIO's API, configuration and on-disk
format. One container is shared across every Fin project (fixed name
`fin_silo`). The S3 API listens on port 9000 and the web console on port
9001, routed through the proxy at `http://silo.localhost`.

Object data is stored in `~/Documents/silo/data` on the host (a bind mount),
so buckets survive container removal and can be inspected directly.

The plug's version maps Silo's date releases to numbers:
`RELEASE.2026-12-07T07-00-00Z` becomes `2026.12.7`.

> [!WARNING] Silo and MinIO share ports
> Silo uses the same host ports as the `minio` plug (9000 and 9001), so the
> two cannot run at the same time. Silo is the maintained replacement.

## Usage

List `silo` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=silo

AWS_ENDPOINT=http://fin_silo:9000
AWS_ACCESS_KEY_ID=fin
AWS_SECRET_ACCESS_KEY=password
AWS_USE_PATH_STYLE_ENDPOINT=true
```

## Connecting

| Property | Value |
| --- | --- |
| S3 endpoint (from containers) | `http://fin_silo:9000` |
| S3 endpoint (from your machine) | `http://127.0.0.1:9000` |
| Web console | `http://silo.localhost` or `http://127.0.0.1:9001` |
| Access key | `fin` |
| Secret key | `password` |
