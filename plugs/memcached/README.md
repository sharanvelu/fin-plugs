---
title: Memcached
summary: Shared Memcached container.
---

## Overview

One Memcached (alpine) container shared across every Fin project (fixed
name `fin_memcached`). Memcached is a pure in-memory cache: there is no
persistence and no authentication, so this plug has no volume and no
credentials. Restarting the container empties the cache.

The plug's version is the Memcached image it pins.

## Usage

List `memcached` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=memcached

CACHE_STORE=memcached
MEMCACHED_HOST=fin_memcached
MEMCACHED_PORT=11211
```

## Connecting

| Property | Value |
| --- | --- |
| Host (from containers) | `fin_memcached:11211` |
| Host (from your machine) | `127.0.0.1:11211` |
| Authentication | none |
