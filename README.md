# wifi-mesh

A mesh-networking evolution of [wifi-system](https://github.com/fitzyracing1/wifi-system), derived from `wifi-system-evolved` (a88b0f4). This repository is separate: the original projects are left unchanged.

## Scope

This first implementation adds a **simulation-first, transport-independent mesh layer**. It does not yet claim interoperability with real Wi-Fi adapters or production-ready cryptography.

### Included
- Neighbor advertisements and learned topology links, both with expiring leases.
- Minimum-cost, loop-free routing that is exact under the hop limit (searches over node and hop count).
- `receive()` decides deliver / forward / drop (duplicate, loop, TTL, no route); `send()` picks the first hop.
- Hop-by-hop forwarding with TTL enforcement and duplicate suppression.
- `Network`: an in-memory simulator that wires nodes together, floods topology, and delivers packets end to end, including link failure and rerouting.
- Deterministic tests for discovery, routing, hop limits, expiry, forwarding, loops, delivery, and failover.

### Planned next
- Signed neighbor advertisements integrated with the original Ed25519 identity model.
- Reliable per-hop delivery (ACKs, bounded retries, backoff).
- Adaptive link-quality and congestion metrics.
- A reviewed end-to-end encryption design.
- Linux monitor-mode integration and hardware test matrix.

## Quick start

Python 3.10+:

```bash
python -m pip install -e ".[dev]"
pytest -q
python examples/mesh_demo.py
```

## Design boundary

The current code models mesh behavior above a link transport. It deliberately does not pretend that arbitrary 802.11 management frames can be forwarded by every adapter/driver. Real-radio integration must be validated against specific hardware, firmware, regulatory rules, and monitor/injection capabilities.

## Status

Early development. Simulation only; not yet a production mesh protocol.
