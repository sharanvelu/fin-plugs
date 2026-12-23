"""Shared MariaDB asset plug (fixed name ``fin_mariadb``)."""

from __future__ import annotations

from fincli.config import Config
from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping
from fincli.plugs.base import VolumeMount


class MariaDBPlug(FinPlug):
    name = "mariadb"
    version = "12.3.4-1"
    plug_type = PlugType.ASSET
    description = "Shared MariaDB database container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="mariadb",
                image="mariadb:12.3.4",
                container_name="fin_mariadb",
                environment={
                    "MARIADB_ROOT_PASSWORD": Config.ASSET_PASSWORD,
                    "MARIADB_USER": Config.ASSET_USERNAME,
                    "MARIADB_PASSWORD": Config.ASSET_PASSWORD,
                    "MARIADB_DATABASE": Config.ASSET_DEFAULT_DATABASE,
                    # Run mariadb-upgrade on start when the data volume was
                    # created by an older MariaDB (e.g. after an image bump).
                    "MARIADB_AUTO_UPGRADE": "1",
                },
                ports=[PortMapping(container=3306, host=3306)],
                volumes=[
                    VolumeMount(host="fin_asset_mariadb", container="/var/lib/mysql")
                ],
            )
        ]
