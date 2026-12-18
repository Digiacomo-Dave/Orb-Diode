#!/usr/bin/env python3

import csv
import ipaddress
import logging
import re

from collections.abc import Iterable

from netboxlabs.diode.sdk.ingester import (
    Device,
    Interface,
    IPAddress,
    Entity,
)

from worker.backend import Backend
from worker.models import Metadata, Policy


class CiscoAPWorker(Backend):

    def setup(self) -> Metadata:
        return Metadata(
            name="cisco_ap_worker",
            app_name="cisco_ap_worker",
            app_version="1.1.0",
        )

    # ---------------------------------------------------------
    # SITE RESOLUTION
    # ---------------------------------------------------------

    def resolve_site(self, hostname, site_map):
        """
        Resolve an AP hostname to a NetBox Site.

        Uses the site_map from agent.yaml.
        Longest matching prefix wins.
        """

        hostname = hostname.strip().upper()

        for prefix in sorted(
            site_map,
            key=lambda value: len(value.strip()),
            reverse=True,
        ):
            if hostname.startswith(prefix.strip().upper()):
                return site_map[prefix]

        return None

    # ---------------------------------------------------------
    # MAC ADDRESS NORMALIZATION
    # ---------------------------------------------------------

    def normalize_mac(self, mac):
        """
        Normalize MAC addresses to aa:bb:cc:dd:ee:ff.
        """

        value = re.sub(
            r"[^0-9A-Fa-f]",
            "",
            mac,
        )

        if len(value) != 12:
            raise ValueError(
                f"Invalid MAC address: {mac}"
            )

        return ":".join(
            value[i:i + 2]
            for i in range(0, 12, 2)
        ).lower()

    # ---------------------------------------------------------
    # VALIDATE IP ADDRESS
    # ---------------------------------------------------------

    def validate_ip(self, address):
        """
        Validate an IPv4 address in CIDR notation.

        The WLC collector supplies the actual subnet mask.
        """

        if "/" not in address:
            raise ValueError(
                f"Missing CIDR prefix: {address}"
            )

        return str(
            ipaddress.IPv4Interface(address)
        )

    # ---------------------------------------------------------
    # BUILD DIODE ENTITIES
    # ---------------------------------------------------------

    def transform_to_diode(self, ap, meta):
        """
        Convert an AP inventory record into Diode entities.

        Device:
          Hostname
          Manufacturer
          Model
          Role
          Site
          Serial
          Optional Tenant
          Primary IPv4

        Interface:
          Wired0
          Ethernet MAC

        IPAddress:
          Management IPv4 in CIDR notation
          Assigned to Wired0
        """

        device_fields = {
            "name": ap["hostname"],
            "device_type": ap["model"],
            "manufacturer": "Cisco",
            "site": meta["site"],
            "role": meta["role"],
            "serial": ap["serial"],
            "status": "active",
        }

        if meta.get("tenant"):
            device_fields["tenant"] = meta["tenant"]

        # Base device used for interface association.
        device_reference = Device(
            **device_fields
        )

        interface = Interface(
            name="Wired0",
            type="1000base-t",
            primary_mac_address=ap["ethernet_mac"],
            device=device_reference,
        )

        ip_address = IPAddress(
            address=ap["ip"],
            status="active",
            assigned_object_interface=interface,
        )

        # Primary device with management IP.
        device = Device(
            **device_fields,
            primary_ip4=ip_address,
        )

        return [
            Entity(device=device),
            Entity(interface=interface),
            Entity(ip_address=ip_address),
        ]

    # ---------------------------------------------------------
    # MAIN WORKER
    # ---------------------------------------------------------

    def run(
        self,
        policy_name: str,
        policy: Policy,
    ) -> Iterable[Entity]:

        scope = policy.scope

        csv_path = scope["csv_path"]
        defaults = scope["defaults"]
        site_map = scope["site_map"]

        preview_only = scope.get(
            "preview_only",
            True,
        )

        if not isinstance(preview_only, bool):
            raise ValueError(
                "preview_only must be true or false"
            )

        if not site_map:
            raise ValueError(
                "site_map is empty"
            )

        if not defaults.get("role"):
            raise ValueError(
                "Wireless AP role is not configured"
            )

        entities = []

        mapped = 0
        skipped = 0

        logging.info(
            "Starting Wireless AP inventory from %s",
            csv_path,
        )

        # -----------------------------------------------------
        # READ CSV
        # -----------------------------------------------------

        with open(
            csv_path,
            newline="",
            encoding="utf-8-sig",
        ) as csv_file:

            reader = csv.DictReader(
                csv_file
            )

            required_columns = {
                "hostname",
                "ip",
                "model",
                "ethernet_mac",
                "serial",
            }

            missing_columns = (
                required_columns
                - set(reader.fieldnames or [])
            )

            if missing_columns:
                raise ValueError(
                    "Missing CSV columns: "
                    + ", ".join(
                        sorted(missing_columns)
                    )
                )

            # -------------------------------------------------
            # PROCESS AP RECORDS
            # -------------------------------------------------

            for row in reader:

                hostname = (
                    row.get("hostname") or ""
                ).strip()

                ip = (
                    row.get("ip") or ""
                ).strip()

                model = (
                    row.get("model") or ""
                ).strip()

                mac = (
                    row.get("ethernet_mac") or ""
                ).strip()

                serial = (
                    row.get("serial") or ""
                ).strip()

                # ---------------------------------------------
                # VALIDATE REQUIRED DATA
                # ---------------------------------------------

                if not all([
                    hostname,
                    ip,
                    model,
                    mac,
                    serial,
                ]):

                    logging.warning(
                        "Skipping CSV line %s: "
                        "missing required AP data",
                        reader.line_num,
                    )

                    skipped += 1
                    continue

                # ---------------------------------------------
                # RESOLVE NETBOX SITE
                # ---------------------------------------------

                site = self.resolve_site(
                    hostname,
                    site_map,
                )

                if not site:

                    logging.warning(
                        "Skipping %s: no Site mapping",
                        hostname,
                    )

                    skipped += 1
                    continue

                # ---------------------------------------------
                # VALIDATE IP AND MAC
                # ---------------------------------------------

                try:

                    ip = self.validate_ip(ip)

                    mac = self.normalize_mac(mac)

                except ValueError as exc:

                    logging.warning(
                        "Skipping %s: %s",
                        hostname,
                        exc,
                    )

                    skipped += 1
                    continue

                # ---------------------------------------------
                # METADATA
                # ---------------------------------------------

                meta = {
                    **defaults,
                    "site": site,
                }

                # Optional per-site Tenant mapping.
                tenant_map = scope.get(
                    "tenant_map",
                    {},
                )

                tenant = tenant_map.get(site)

                if tenant:
                    meta["tenant"] = tenant

                # ---------------------------------------------
                # AP RECORD
                # ---------------------------------------------

                ap = {
                    "hostname": hostname,
                    "ip": ip,
                    "model": model,
                    "ethernet_mac": mac,
                    "serial": serial,
                }

                mapped += 1

                # ---------------------------------------------
                # PREVIEW MODE
                # ---------------------------------------------

                if preview_only:

                    logging.info(
                        "PREVIEW: %s | Site: %s | "
                        "Model: %s | Serial: %s | "
                        "MAC: %s | IP: %s | Tenant: %s",
                        hostname,
                        site,
                        model,
                        serial,
                        mac,
                        ip,
                        meta.get("tenant", "Not Set"),
                    )

                    continue

                # ---------------------------------------------
                # BUILD DIODE ENTITIES
                # ---------------------------------------------

                try:

                    ap_entities = (
                        self.transform_to_diode(
                            ap,
                            meta,
                        )
                    )

                    entities.extend(
                        ap_entities
                    )

                    logging.info(
                        "Prepared %s -> %s",
                        hostname,
                        site,
                    )

                except Exception:

                    logging.exception(
                        "Failed to transform AP %s",
                        hostname,
                    )

                    skipped += 1

        # -----------------------------------------------------
        # SUMMARY
        # -----------------------------------------------------

        logging.info(
            "%s: %s APs mapped, "
            "%s skipped, "
            "%s entities prepared",
            policy_name,
            mapped,
            skipped,
            len(entities),
        )

        return entities
