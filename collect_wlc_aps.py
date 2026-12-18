#!/usr/bin/env python3

import argparse
import csv
import ipaddress
import os
import re
import sys
import tempfile

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from netmiko import ConnectHandler


# ---------------------------------------------------------
# WIRELESS CONTROLLERS
# ---------------------------------------------------------

CONTROLLERS = {
    "WLC-01": "X.X.X.X",
    "WLC-02": "X.X.X.X",

}


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

COMMAND = "show ap config general"

DEFAULT_OUTPUT = (
    Path("/opt/Orb/ap-inventory/wireless_aps.csv")
)

CSV_FIELDS = [
    "hostname",
    "ip",
    "controller",
    "model",
    "ethernet_mac",
    "serial",
]


# ---------------------------------------------------------
# HELPERS
# ---------------------------------------------------------

def normalize_mac(mac):
    """
    Convert Cisco MAC notation to colon-separated format.
    """

    value = re.sub(r"[^0-9A-Fa-f]", "", mac)

    if len(value) != 12:
        raise ValueError(f"Invalid MAC address: {mac}")

    return ":".join(
        value[i:i + 2]
        for i in range(0, 12, 2)
    ).lower()


def convert_to_cidr(ip, netmask):
    """
    Convert an IP address and subnet mask into CIDR notation.
    """

    address = ipaddress.IPv4Interface(
        f"{ip}/{netmask}"
    )

    return str(address)


# ---------------------------------------------------------
# PARSE AP CONFIGURATION
# ---------------------------------------------------------

def parse_ap_config(output, controller):
    """
    Parse show ap config general output.

    Each AP begins with:

        Cisco AP Name : APNAME

    Extract only the fields required for NetBox.
    """

    records = []
    current_ap = None

    fields = {
        "Cisco AP Name": "hostname",
        "IP Address": "ip",
        "IP Netmask": "netmask",
        "AP Model": "model",
        "AP Serial Number": "serial",
        "MAC Address": "ethernet_mac",
    }

    def finalize_ap(ap):

        if not ap:
            return

        required = [
            "hostname",
            "ip",
            "netmask",
            "model",
            "serial",
            "ethernet_mac",
        ]

        missing = [
            field
            for field in required
            if not ap.get(field)
        ]

        if missing:
            raise ValueError(
                f"{controller}: {ap.get('hostname', 'UNKNOWN')} "
                f"missing fields: {', '.join(missing)}"
            )

        record = {
            "hostname": ap["hostname"],
            "ip": convert_to_cidr(
                ap["ip"],
                ap["netmask"],
            ),
            "controller": controller,
            "model": ap["model"],
            "ethernet_mac": normalize_mac(
                ap["ethernet_mac"]
            ),
            "serial": ap["serial"],
        }

        records.append(record)

    for line in output.splitlines():

        line = line.strip()

        if ":" not in line:
            continue

        key, value = line.split(":", 1)

        key = key.strip()
        value = value.strip()

        # New AP record
        if key == "Cisco AP Name":

            finalize_ap(current_ap)

            current_ap = {
                "hostname": value
            }

            continue

        if current_ap is None:
            continue

        if key in fields:

            field_name = fields[key]

            current_ap[field_name] = value

    # Process final AP
    finalize_ap(current_ap)

    if not records:
        raise ValueError(
            f"{controller}: No AP records found"
        )

    return records


# ---------------------------------------------------------
# COLLECT FROM WLC
# ---------------------------------------------------------

def collect_aps(controller, address, username, password):

    print(
        f"Connecting to {controller} ({address})...",
        flush=True,
    )

    with ConnectHandler(
        device_type="cisco_ios",
        host=address,
        username=username,
        password=password,
        conn_timeout=15,
    ) as connection:

        output = connection.send_command(
            COMMAND,
            read_timeout=300,
        )

    records = parse_ap_config(
        output,
        controller,
    )

    print(
        f"{controller}: Collected {len(records)} APs",
        flush=True,
    )

    return records


# ---------------------------------------------------------
# COMBINE RESULTS
# ---------------------------------------------------------

def combine_rows(results):
    """
    Combine all WLC results.

    Deduplicate APs using their serial numbers.
    Reject conflicting records.
    """

    by_serial = {}
    by_hostname = {}

    for controller in CONTROLLERS:

        for row in results[controller]:

            serial = row["serial"].upper()
            hostname = row["hostname"].upper()

            existing = by_serial.get(serial)

            if existing:

                fields_to_compare = [
                    "hostname",
                    "ip",
                    "model",
                    "ethernet_mac",
                ]

                if any(
                    existing[field] != row[field]
                    for field in fields_to_compare
                ):

                    raise ValueError(
                        f"Conflicting AP serial {serial} "
                        f"between {existing['controller']} "
                        f"and {controller}"
                    )

                continue

            if hostname in by_hostname:

                raise ValueError(
                    f"Duplicate hostname {hostname} "
                    f"with different serial numbers"
                )

            by_serial[serial] = row
            by_hostname[hostname] = serial

    if not by_serial:

        raise ValueError(
            "No AP records collected"
        )

    return sorted(
        by_serial.values(),
        key=lambda row: row["hostname"].upper(),
    )


# ---------------------------------------------------------
# WRITE CSV
# ---------------------------------------------------------

def publish_csv(path, rows):
    """
    Write CSV atomically.

    Existing CSV is preserved if collection fails.
    """

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}.",
            delete=False,
        ) as handle:

            temporary_path = Path(
                handle.name
            )

            writer = csv.DictWriter(
                handle,
                fieldnames=CSV_FIELDS,
            )

            writer.writeheader()
            writer.writerows(rows)

        temporary_path.chmod(0o640)

        os.replace(
            temporary_path,
            path,
        )

    finally:

        if temporary_path is not None:

            temporary_path.unlink(
                missing_ok=True
            )


# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Collect Cisco Wireless AP inventory "
            "from Catalyst 9800 controllers"
        )
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
    )

    args = parser.parse_args()

    username = os.environ.get(
        "DEVICE_USERNAME"
    )

    password = os.environ.get(
        "DEVICE_PASSWORD"
    )

    if not username or not password:

        parser.error(
            "DEVICE_USERNAME and DEVICE_PASSWORD "
            "must be configured"
        )

    results = {}
    failed = False

    print(
        "\nStarting Cisco WLC AP collection...\n",
        flush=True,
    )

    with ThreadPoolExecutor(
        max_workers=3
    ) as executor:

        futures = {
            executor.submit(
                collect_aps,
                controller,
                address,
                username,
                password,
            ): controller

            for controller, address
            in CONTROLLERS.items()
        }

        for future in as_completed(futures):

            controller = futures[future]

            try:

                results[controller] = (
                    future.result()
                )

            except Exception as exc:

                print(
                    f"ERROR: {controller}: {exc}",
                    file=sys.stderr,
                )

                failed = True

    if failed:

        print(
            "Collection failed. "
            "Existing CSV was not replaced.",
            file=sys.stderr,
        )

        return 1

    try:

        rows = combine_rows(
            results
        )

        publish_csv(
            args.output,
            rows,
        )

    except (ValueError, OSError) as exc:

        print(
            f"ERROR: {exc}",
            file=sys.stderr,
        )

        return 1

    print(
        "\nCollection completed successfully."
    )

    print(
        f"Total APs: {len(rows)}"
    )

    print(
        f"CSV saved: {args.output}"
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
