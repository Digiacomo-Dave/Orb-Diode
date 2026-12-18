# ORB / Diode Network Discovery

ORB agent configuration and custom workers used to discover network infrastructure and ingest device information into NetBox through Diode.

This directory contains the ORB agent configuration, Docker launcher, worker definitions, and custom discovery workers.

## Directory Structure

```text
orb-diode/
├── README.md
├── collect_wlc_aps.py
├── run_ap_collector.sh 
├── Network_Discovery.sh
├── agent.yaml
├── workers.txt
└── workers
    ├── cisco_ftd_worker/
    └── cisco_ap_worker/
```

## Components

### Network_Discovery.sh

Starts the ORB agent as a Docker container using host networking.

The script:

- Provides device login credentials to the container
- Mounts the local ORB directory into the container
- Mounts the NetBox Enterprise CA certificate
- Defines the custom worker installation file
- Starts ORB using `agent.yaml`

Run with:

```bash
chmod +x Network_Discovery.sh
./Network_Discovery.sh
```

### agent.yaml

Contains the ORB agent configuration and discovery policies.

The configuration can include standard device discovery as well as custom worker backends for devices requiring specialized collection or processing.

### workers.txt

Defines additional Python packages or custom workers that must be installed by the ORB agent.

### Custom Workers

Custom workers are used where standard ORB device discovery is not sufficient.

Examples include:

- Cisco FTD firewalls
- Cisco autonomous access points
- Devices requiring specialized parsing or filtering

## Requirements

The host running ORB requires:

- Docker
- Network connectivity to the devices being discovered
- Connectivity to the Diode endpoint
- Appropriate device credentials
- NetBox Enterprise CA certificate when required

## CA Certificate

The launcher expects the NetBox Enterprise CA certificate to be available locally as:

```text
nbe-ca.crt
```

The certificate is mounted read-only inside the container at:

```text
/opt/orb/nbe-ca.crt
```

The actual certificate should not be stored in this repository.

## Device Credentials

The sanitized `Network_Discovery.sh` contains placeholders:

```bash
export DEVICE_USERNAME="DEVICE LOGIN"
export DEVICE_PASSWORD="DEVICE PASSWORD"
```

Replace these with the appropriate credentials before running the agent.

Do not commit production credentials to this repository.

## Docker

The ORB agent is currently launched using:

```text
netboxlabs/orb-agent:develop
```

The local ORB directory is mounted inside the container as:

```text
/opt/orb
```

ORB then starts using:

```text
/opt/orb/agent.yaml
```

## Security

Before committing any ORB or Diode configuration to this repository, check for:

- Device usernames and passwords
- API tokens
- Diode client secrets
- Internal IP addresses
- Internal DNS names
- Certificates and private keys
- Production device inventories

Replace environment-specific values with descriptive placeholders where appropriate.

The repository should contain the configuration and code required to reproduce the ORB/Diode setup without containing production credentials or sensitive infrastructure information.
