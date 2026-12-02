#!/usr/bin/env python

import os
import re
import logging

from netmiko import ConnectHandler


_FTD_HOSTNAME_RE = re.compile(
    r"-+\[\s*(.+?)\s*\]-+"
)

_FTD_VERSION_RE = re.compile(
    r"Version\s+([\d.]+)\s+\(Build\s+(\d+)\)",
    re.IGNORECASE
)

_FTD_MODEL_RE = re.compile(
    r"Model\s*:\s*(.+?)\s*(?:\(\d+\)|Version)",
    re.IGNORECASE
)


class CiscoFTDCollector:

    def __init__(self):

        self.username = os.environ["DEVICE_USERNAME"]
        self.password = os.environ["DEVICE_PASSWORD"]

    def collect(self, ip):

        conn = ConnectHandler(
            device_type="cisco_ftd",
            host=ip,
            username=self.username,
            password=self.password,
            timeout=30,
            global_delay_factor=4,
            fast_cli=False
        )

        try:

            version_raw = conn.send_command(
                "show version"
            )

            inventory_raw = conn.send_command(
                "show inventory"
            )

            interfaces_raw = conn.send_command(
                "show interface"
            )

            hostname = self.parse_hostname(
                version_raw,
                ip
            )

            model = self.parse_model(
                version_raw
            )

            version = self.parse_version(
                version_raw
            )

            serial = self.parse_serial(
                inventory_raw
            )

            interfaces = self.parse_interfaces(
                interfaces_raw,
            )


            return {
                "hostname": hostname,
                "vendor": "Cisco",
                "model": model,
                "os_version": version,
                "serial": serial,
                "ip": ip,
                "interfaces": interfaces
            }

        finally:
            conn.disconnect()

    def _netmask_to_prefix(self, netmask: str) -> int:
        """Convert dotted-decimal netmask to CIDR prefix length."""
        return sum(
            bin(int(octet)).count("1")
            for octet in netmask.split(".")
        )




    def parse_hostname(
        self,
        version_raw,
        default
    ):

        match = _FTD_HOSTNAME_RE.search(
            version_raw
        )

        if match:
            return match.group(1)

        return default

    def parse_model(
        self,
        version_raw
    ):

        match = _FTD_MODEL_RE.search(
            version_raw
        )

        if match:
            return match.group(1).strip()

        return "Unknown"

    def parse_version(
        self,
        version_raw
    ):

        match = _FTD_VERSION_RE.search(
            version_raw
        )

        if match:
            return f"{match.group(1)}.{match.group(2)}"

        return "Unknown"

    def parse_serial(
        self,
        inventory_raw
    ):

        serial_match = re.search(
            r"SN:\s*(\S+)",
            inventory_raw,
            re.IGNORECASE
        )

        if serial_match:
            return serial_match.group(1)

        return "Unknown"

    def parse_interfaces(self, interfaces_raw):

        import re

        ignored_interface_names = {
            "Management1/1",
        }

        ignored_interface_descriptions = {
            "management",
            "failover",
            "state",
            "state-link"
        }


        interfaces = []
        current = None

        for line in interfaces_raw.splitlines():

            line = line.strip()

            if line.startswith("Interface "):

                if current:
                    interfaces.append(current)

                name = re.search(
                    r'Interface\s+(\S+)',
                    line
                )

                zone = re.search(
                    r'"([^"]*)"',
                    line
                )

                current = {
                    "name": name.group(1) if name else "",
                    "description": zone.group(1) if zone else "",
                    "ip": None,
                    "mask": None,
                    "cidr": None,
                    "mac": None
                }

            elif "IP address" in line and current:

                match = re.search(
                    r"IP address\s+(\S+),\s+subnet mask\s+(\S+)",
                    line
                )

                if match:
                    interface_name = (
                        current["name"]
                        .strip()
                        .casefold()
                    )

                    interface_description = (
                        current["description"]
                        .strip()
                        .casefold()
                    )

                    ignore_ip = (
                        interface_name in ignored_interface_names
                        or interface_description in ignored_interface_descriptions
                    )

                    if ignore_ip:
                        logging.warning(
                            "SKIPPING IP: interface=%r description=%r "
                            "address=%s mask=%s",
                            current["name"],
                            current["description"],
                            match.group(1),
                            match.group(2),
                        )
                    else:
                        ip = match.group(1)
                        mask = match.group(2)

                        current["ip"] = ip
                        current["mask"] = mask
                        current["cidr"] = (
                            f"{ip}/{self._netmask_to_prefix(mask)}"
                        )

            elif "MAC address" in line and current:

                match = re.search(
                    r'MAC address\s+(\S+)',
                    line
                )

                if match:
                    current["mac"] = match.group(1).rstrip(",")

        if current:
            interfaces.append(current)

        return interfaces
