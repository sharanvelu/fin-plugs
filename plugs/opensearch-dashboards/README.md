---
title: OpenSearch Dashboards
summary: Shared OpenSearch Dashboards web UI container (requires the opensearch asset).
---

## Overview

One OpenSearch Dashboards container shared across every Fin project (fixed
name `fin_opensearch_dashboards`), serving the web UI on port 5601. It
connects to the shared `fin_opensearch` cluster from the `opensearch` plug,
so enable that asset too, or Dashboards has nothing to talk to.

Both run with the security plugin disabled (the standard OpenSearch
local-development setup), so no credentials are involved. Data sources,
workspaces and the new Discover experience are enabled.

The plug's version is the Dashboards image it pins. Keep it on the same
minor line as the `opensearch` plug.

## Usage

List both plugs in `FIN_PLUGS` and run `fin up`:

```dotenv filename=.env
FIN_PLUGS=opensearch,opensearch-dashboards
```

## Connecting

| Property | Value |
| --- | --- |
| Web UI | `http://opensearch-dashboards.localhost` or `http://127.0.0.1:5601` |
| Cluster | `http://fin_opensearch:9200` |
| Authentication | none |
