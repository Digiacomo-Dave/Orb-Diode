#!/usr/bin/env python

import logging

from netboxlabs.diode.sdk.ingester import (
    Device,
    Interface,
    IPAddress,
    Entity
)

from worker.backend import Backend
from worker.models import Metadata, Policy

from cisco_ftd_worker.collector import CiscoFTDCollector


class CiscoFTDWorker(Backend):

    def setup(self) -> Metadata:

        return Metadata(
            name="cisco_ftd_worker",
            app_name="cisco_ftd_worker",
            app_version="1.0.0"
        )

    def transform_to_diode(
        self,
        ftd,
        meta
    ):

        device = Device(
            name=ftd["hostname"],
            device_type=ftd["model"],
            manufacturer="Cisco",
            site=meta["site"],
            role=meta["role"],
            tenant=meta["tenant"],
            serial=ftd["serial"],
            status="active",

            primary_ip4=IPAddress(
                address=ftd["ip"],
                status="active",

                assigned_object_interface=Interface(
                    name="Management0/0",
                    type="1000base-t",

                    device=Device(
                        name=ftd["hostname"],
                        device_type=ftd["model"],
                        manufacturer="Cisco",
                        site=meta["site"],
                        role=meta["role"],
                        tenant=meta["tenant"],
                        serial=ftd["serial"],
                        status="active"
                    )
                )
            )
        )

        return Entity(device=device)

    def run(
        self,
        policy_name: str,
        policy: Policy
    ):

        collector = CiscoFTDCollector()

        entities = []

        defaults = policy.config.defaults

        for ftd_target in policy.scope:

            ftd_target = {
                **defaults,
                **ftd_target,
                **ftd_target.get("override_defaults", {})
            }

            try:

                ftd = collector.collect(
                    ftd_target["hostname"]
                )

                logging.info(
                    f"Collected {ftd['hostname']}"
                )

                entities.append(
                    self.transform_to_diode(
                        ftd,
                        ftd_target
                    )
                )

                for interface in ftd.get("interfaces", []):

                    iface = Interface(
                        name=interface["name"],
                        type="1000base-t",
                        description=interface["description"],
                        primary_mac_address=interface["mac"],
                        device=Device(
                            name=ftd["hostname"],
                            site=ftd_target["site"],
                            tenant=ftd_target["tenant"]
                        )
                    )



                    entities.append(
                        Entity(
                            interface=iface
                        )
                    )




                    if interface.get("cidr"):

                        entities.append(
                            Entity(
                                ip_address=IPAddress(
                                    address=interface["cidr"],
                                    status="active",
                                    assigned_object_interface=iface
                                )
                            )
                        )



            except Exception as exc:

                logging.error(
                    f"{ftd_target['hostname']} : {exc}"
                )

        logging.info(
            f"Returning {len(entities)} entities"
        )

        return entities
