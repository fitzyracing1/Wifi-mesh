# wifi-system-evolved

A mesh-networking evolution of [wifi-system](https://github.com/fitzyracing1/wifi-system). This repository is separate: the original project is left unchanged.

## Scope

This first implementation adds a **simulation-first, transport-independent mesh layer**. It does not yet claim interoperability with real Wi-Fi adapters or production-ready cryptography.

### Included
- Neighbor advertisements with expiry.
- Route discovery using bounded, loop-free path selection.
- Hop-by-hop forwarding with TTL enforcement.
- Duplicate-message suppression.
- Deterministic tests for discovery, routing, forwarding, loops, expiry, and delivery.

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
