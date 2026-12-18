#!/bin/bash


export INSTALL_WORKERS_PATH=/opt/orb/workers.txt
export DEVICE_USERNAME="DEVICE LOGIN"
export DEVICE_PASSWORD="DEVICE PASSWORD"

# OR OPTIONALLY, load Credentials from a file

# Load shared credentials
source /opt/Orb/device-credentials.sh

docker run -d --rm \
  --net=host \
  -v "$(pwd)":/opt/orb \
  -v "$(pwd)/nbe-ca.crt:/opt/orb/nbe-ca.crt:ro" \
  -e DIODE_CLIENT_ID \
  -e DIODE_CLIENT_SECRET \
  -e DEVICE_USERNAME \
  -e DEVICE_PASSWORD \
  -e INSTALL_WORKERS_PATH \
  -e DIODE_CERT_FILE=/opt/orb/nbe-ca.crt \
  netboxlabs/orb-agent:develop \
  run -c "/opt/orb/agent.yaml"
