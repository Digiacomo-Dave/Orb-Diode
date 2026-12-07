#!/usr/bin/env python

import logging

from collections.abc import Iterable

from netboxlabs.diode.sdk.ingester import (
    Device,
    Interface,
    IPAddress,
    Entity
)

from worker.backend import Backend
from worker.models import Metadata, Policy

from cisco_ap_worker.collector import CiscoAPCollector


class CiscoAPWorker(Backend):

    def setup(self) -> Metadata:

        return Metadata(
            name="cisco_ap_worker",
            app_name="cisco_ap_worker",
            app_version="1.0.0"
        )

    def transform_to_diode(
        self,
        ap,
        meta
    ):

        device = Device(
            name=ap["hostname"],
            device_type=ap["model"],
            manufacturer="Cisco",
            site=meta["site"],
            role=meta["role"],
            tenant=meta["tenant"],
            serial=ap["serial"],
            status="active",

            primary_ip4=IPAddress(
                address=ap["ip"],
                status="active",

                assigned_object_interface=Interface(

                    name="Wired0",
                    type="1000base-t",
                    primary_mac_address=ap["mac"],

                    device=Device(
                        name=ap["hostname"],
                        device_type=ap["model"],
                        manufacturer="Cisco",
                        site=meta["site"],
                        role=meta["role"],
                        tenant=meta["tenant"],
                        serial=ap["serial"],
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
        collector = CiscoAPCollector()

        entities = []

        defaults = policy.scope["defaults"]
        for ap_target in policy.scope["devices"]:

            ap_target = {
                **defaults,
                **ap_target
            }
            
            try:

                ap = collector.collect(
                    ap_target["ip"]
                )

                logging.info(
                    f"Collected {ap['hostname']}"
                )

                entities.append(
                    self.transform_to_diode(
                        ap,
                        ap_target
                    )
                )

            except Exception as exc:

                logging.error(
                    f"{ap_target['ip']} : {exc}"
                )

        logging.info(
            f"Returning {len(entities)} entities"
        )

        return entities
