#!/usr/bin/env python

import os
import re
import ipaddress

from netmiko import ConnectHandler


class CiscoAPCollector:

    def __init__(self):

        self.username = os.environ["AP_USERNAME"]
        self.password = os.environ["AP_PASSWORD"]
        self.enable = os.environ["AP_ENABLE_PASSWORD"]

    def parse_hostname(self, version_output):

        match = re.search(
            r"^(\S+)\s+uptime is",
            version_output,
            re.MULTILINE
        )

        return match.group(1) if match else None

    def parse_serial(self, inventory_output, version_output):

        text = inventory_output + "\n" + version_output

        patterns = [
            r"SN:\s*(\S+)",
            r"Processor board ID\s+(\S+)"
        ]

        for pattern in patterns:

            match = re.search(
                pattern,
                text
            )

            if match:
                return match.group(1)

        return None

    def parse_model(self, inventory_output, version_output):

        text = inventory_output + "\n" + version_output

        patterns = [
            r"PID:\s*(\S+)",
            r"Product\/Model Number\s*:\s*(\S+)"
        ]

        for pattern in patterns:

            match = re.search(
                pattern,
                text
            )

            if match:
                return match.group(1)

        return "Unknown"

    def parse_ip(self, wired_output):

        ip_match = re.search(
            r"inet addr:\s*(\S+)",
            wired_output
        )

        mask_match = re.search(
            r"Mask:\s*(\S+)",
            wired_output
        )

        if not ip_match:
            return None

        address = ip_match.group(1)

        mask = mask_match.group(1)

        prefix = ipaddress.IPv4Network(
            f"0.0.0.0/{mask}"
        ).prefixlen

        return f"{address}/{prefix}"

    def parse_mac(self, wired_output):

        match = re.search(
            r"HWaddr\s+([0-9A-Fa-f:]+)",
            wired_output
        )

        return match.group(1) if match else None

    def collect(self, ip):

        conn = ConnectHandler(
            device_type="cisco_ios",
            host=ip,
            username=self.username,
            password=self.password,
            secret=self.enable,
            timeout=30
        )

        conn.enable()

        version = conn.send_command(
            "show version"
        )

        inventory = conn.send_command(
            "show inventory"
        )

        wired = conn.send_command(
            "show interfaces wired 0"
        )

        conn.disconnect()

        return {
            "hostname": self.parse_hostname(version),
            "serial": self.parse_serial(
                inventory,
                version
            ),
            "model": self.parse_model(
                inventory,
                version
            ),
            "ip": self.parse_ip(
                wired
            ),
            "mac": self.parse_mac(
                wired
            )
        }
