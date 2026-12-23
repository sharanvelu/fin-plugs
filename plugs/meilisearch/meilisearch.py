"""Shared MeiliSearch asset plug (fixed name ``fin_meilisearch``).

Fin's shared ``Config.ASSET_PASSWORD`` doubles as the master key that guards
both the search API and the web UI at ``http://localhost:7700``.
"""

from __future__ import annotations

from fincli.config import Config
from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping
from fincli.plugs.base import VolumeMount


class MeiliSearchPlug(FinPlug):
    name = "meilisearch"
    version = "1.60.2-1"
    plug_type = PlugType.ASSET
    description = "Shared MeiliSearch search engine container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="meilisearch",
                image="getmeili/meilisearch:v1.60.2",
                container_name="fin_meilisearch",
                environment={
                    "MEILI_MASTER_KEY": Config.ASSET_PASSWORD,
                    "MEILI_NO_ANALYTICS": "true",
                },
                ports=[PortMapping(container=7700, host=7700)],
                volumes=[
                    VolumeMount(host="fin_asset_meilisearch", container="/meili_data")
                ],
                web_exposed=True,
                web_port=7700,
            )
        ]
