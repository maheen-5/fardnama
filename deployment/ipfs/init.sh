#!/bin/sh
# Runs each time the Kubo container starts (mounted at /container-init.d/001-private-network.sh).
# Together with swarm.key and LIBP2P_FORCE_PNET=1 (see docker-compose.ipfs.yml) this makes the
# node private. This file must keep LF line endings (see .gitattributes).
set -eu

printf '%s\n' 'Applying private IPFS configuration...'

# A private network cannot use AutoConf: it downloads the PUBLIC network's settings, and Kubo
# refuses to start if both are on.
ipfs config --json AutoConf.Enabled false

# No public bootstrap peers, no public name servers or routers.
ipfs config --json Bootstrap '[]'
printf '%s\n' 'Bootstrap list emptied.'

# These may hold "auto" placeholders that only make sense with AutoConf. Clear them. A setting
# that this Kubo version does not know is reported and skipped instead of stopping the start.
try() { "$@" || printf '%s\n' "Warning: could not run: $*" >&2; }
try ipfs config --json DNS.Resolvers '{}'
try ipfs config --json Routing.DelegatedRouters '[]'
try ipfs config --json Ipns.DelegatedPublishers '[]'

# One private node: no DHT or public routing lookups, no local-network discovery.
ipfs config Routing.Type none
ipfs config --json Discovery.MDNS.Enabled false
ipfs config --json Swarm.DisableNatPortMap true

# The RPC API listens inside the container so the backend can reach it. The compose file decides
# who can reach it from outside (127.0.0.1 only). The HTTP gateway stays closed to the outside.
ipfs config Addresses.API /ip4/0.0.0.0/tcp/5001
ipfs config Addresses.Gateway /ip4/127.0.0.1/tcp/8080

printf '%s\n' 'Private IPFS init complete.'
