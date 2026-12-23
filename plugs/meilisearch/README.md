---
title: Meilisearch
summary: Shared Meilisearch search engine container.
---

## Overview

One Meilisearch container shared across every Fin project (fixed name
`fin_meilisearch`). Indexes persist in the `fin_asset_meilisearch` volume.
Analytics are turned off.

Fin's shared asset password doubles as the master key, which guards both the
search API and the built-in web UI. The UI is routed through the proxy at
`http://meilisearch.localhost` and is also on `http://127.0.0.1:7700`.

The plug's version is the Meilisearch image it pins.

## Usage

List `meilisearch` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=meilisearch

SCOUT_DRIVER=meilisearch
MEILISEARCH_HOST=http://fin_meilisearch:7700
MEILISEARCH_KEY=password
```

## Connecting

| Property | Value |
| --- | --- |
| API (from containers) | `http://fin_meilisearch:7700` |
| API (from your machine) | `http://127.0.0.1:7700` |
| Web UI | `http://meilisearch.localhost` |
| Master key | `password` |
