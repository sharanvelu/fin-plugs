---
title: Redis
summary: Shared Redis container.
---

## Overview

One Redis (alpine) container shared across every Fin project (fixed name
`fin_redis`). Data persists in the `fin_asset_redis` volume.

The plug's version is the Redis image it pins. The 7.4 line is published
too: `fin plugs install redis --version=7.4.12`.

No authentication is configured: connect with just the hostname and port.

## Usage

List `redis` in `FIN_PLUGS` (or enable it everywhere with
`fin config enable redis`) and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=redis

REDIS_HOST=fin_redis
REDIS_PORT=6379
```

## Connecting

| Property | Value |
| --- | --- |
| Host (from containers) | `fin_redis` |
| Host (from your machine) | `127.0.0.1:6379` |
| Authentication | none |
