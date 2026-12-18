#!/bin/bash
set -e

source /opt/Orb/device-credentials.sh

/usr/bin/python3.9 /opt/ap/collect_wlc_aps.py
