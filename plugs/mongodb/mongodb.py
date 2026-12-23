"""Shared MongoDB asset plug (fixed name ``fin_mongodb``)."""

from __future__ import annotations

from fincli.config import Config
from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping
from fincli.plugs.base import VolumeMount


class MongoDBPlug(FinPlug):
    name = "mongodb"
    version = "9.0.9-1"
    plug_type = PlugType.ASSET
    description = "Shared MongoDB database container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="mongodb",
                image="mongo:9.0.9",
                container_name="fin_mongodb",
                environment={
                    "MONGO_INITDB_ROOT_USERNAME": Config.ASSET_USERNAME,
                    "MONGO_INITDB_ROOT_PASSWORD": Config.ASSET_PASSWORD,
                    "MONGO_INITDB_DATABASE": Config.ASSET_DEFAULT_DATABASE,
                },
                ports=[PortMapping(container=27017, host=27017)],
                volumes=[VolumeMount(host="fin_asset_mongodb", container="/data/db")],
            )
        ]
