"""Shared Microsoft SQL Server asset plug (fixed name ``fin_mssql``).

SQL Server enforces SA password complexity (8+ characters spanning at least
three of: uppercase, lowercase, digits, symbols) and refuses to start
otherwise. Fin's shared ``Config.ASSET_PASSWORD`` ("password") is lowercase
only and fails that check on its own, so the SA password appends a fixed
suffix that pushes it over the complexity bar while still deriving from the
shared config value rather than hardcoding a credential outright.
"""

from __future__ import annotations

from fincli.config import Config
from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping
from fincli.plugs.base import VolumeMount


class MSSQLPlug(FinPlug):
    name = "mssql"
    version = "2025.11.1-1"
    plug_type = PlugType.ASSET
    description = "Shared Microsoft SQL Server container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="mssql",
                image="mcr.microsoft.com/mssql/server:2025-CU11-GDR1-ubuntu-24.04",
                container_name="fin_mssql",
                environment={
                    "ACCEPT_EULA": "Y",
                    "MSSQL_SA_PASSWORD": f"{Config.ASSET_PASSWORD}A1!",
                },
                ports=[PortMapping(container=1433, host=1433)],
                volumes=[
                    VolumeMount(host="fin_asset_mssql", container="/var/opt/mssql")
                ],
            )
        ]
