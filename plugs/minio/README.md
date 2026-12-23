---
title: MinIO
summary: Shared MinIO S3-compatible object storage container.
---

## Overview

One MinIO container shared across every Fin project (fixed name
`fin_minio`): an S3-compatible object store for local development. The S3
API listens on port 9000 and the web console on port 9001. Both are
published to the host, and the console is also routed through the proxy at
`http://minio.localhost`.

Object data is stored in `~/Documents/minio/data` on the host (a bind mount,
not a named volume), so buckets survive container removal and can be
inspected directly.

> [!WARNING] MinIO no longer publishes public images
> MinIO stopped publishing pullable images, so this plug cannot pin an exact
> image version. The `silo` plug runs the maintained community fork with the
> same API, ports and on-disk format. The two use the same host ports, so
> run only one of them.

## Usage

List `minio` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=minio

AWS_ENDPOINT=http://fin_minio:9000
AWS_ACCESS_KEY_ID=fin
AWS_SECRET_ACCESS_KEY=password
AWS_USE_PATH_STYLE_ENDPOINT=true
```

## Connecting

| Property | Value |
| --- | --- |
| S3 endpoint (from containers) | `http://fin_minio:9000` |
| S3 endpoint (from your machine) | `http://127.0.0.1:9000` |
| Web console | `http://minio.localhost` or `http://127.0.0.1:9001` |
| Access key | `fin` |
| Secret key | `password` |
