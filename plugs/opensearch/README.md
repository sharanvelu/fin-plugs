---
title: OpenSearch
summary: Shared single-node OpenSearch search and analytics container.
---

## Overview

One single-node OpenSearch container shared across every Fin project (fixed
name `fin_opensearch`). Data persists in the `fin_asset_opensearch` volume.
The JVM heap is capped at 512 MB.

The security plugin is disabled, which is the standard OpenSearch
local-development setup, so the cluster needs no credentials. (OpenSearch
2.12 and newer reject weak admin passwords, so Fin's shared asset password
cannot seed a secured cluster.)

Pair it with the `opensearch-dashboards` plug for the web UI. The plug's
version is the OpenSearch image it pins.

## Usage

List `opensearch` in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=opensearch,opensearch-dashboards

OPENSEARCH_HOST=http://fin_opensearch:9200
```

## Connecting

| Property | Value |
| --- | --- |
| REST API (from containers) | `http://fin_opensearch:9200` |
| REST API (from your machine) | `http://127.0.0.1:9200` |
| Performance analyzer | port `9600` |
| Authentication | none (security plugin disabled) |
