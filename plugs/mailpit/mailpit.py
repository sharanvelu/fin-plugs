"""Shared Mailpit asset plug (fixed name ``fin_mailpit``).

Mailpit catches all outbound mail from every Fin project on the shared SMTP
port 1025 (no auth) and shows it in a web UI at ``http://localhost:8025``.
"""

from __future__ import annotations

from fincli.plugs.base import ContainerSpec
from fincli.plugs.base import FinPlug
from fincli.plugs.base import PlugType
from fincli.plugs.base import PortMapping


class MailpitPlug(FinPlug):
    name = "mailpit"
    version = "1.35.1-1"
    plug_type = PlugType.ASSET
    description = "Shared Mailpit SMTP catch-all + web UI container."

    def asset_specs(self, env) -> list[ContainerSpec]:
        return [
            ContainerSpec(
                service="mailpit",
                image="axllent/mailpit:v1.35.1",
                container_name="fin_mailpit",
                ports=[
                    # SMTP.
                    PortMapping(container=1025, host=1025),
                    # Web UI.
                    PortMapping(container=8025, host=8025),
                ],
                web_exposed=True,
                web_port=8025,
            )
        ]
