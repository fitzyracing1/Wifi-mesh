"""A tiny in-memory network that wires MeshNodes together for end-to-end simulation."""

from __future__ import annotations

from dataclasses import dataclass, field

from .mesh import Action, MeshNode, Outcome


class SimClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


@dataclass
class Delivery:
    delivered: bool
    hops: tuple[str, ...] = ()
    reason: str = ""
    payload: bytes = b""
    trace: list[str] = field(default_factory=list)


class Network:
    """Radio-less network: links are explicit, topology is shared by simple flooding."""

    def __init__(self, *, max_hops: int = 16, lease_seconds: float = 30.0) -> None:
        self.clock = SimClock()
        self.max_hops = max_hops
        self.lease_seconds = lease_seconds
        self.nodes: dict[str, MeshNode] = {}
        self.links: dict[frozenset[str], float] = {}

    def add_node(self, node_id: str) -> MeshNode:
        if node_id not in self.nodes:
            self.nodes[node_id] = MeshNode(node_id, clock=self.clock, max_hops=self.max_hops)
        return self.nodes[node_id]

    def add_link(self, left: str, right: str, metric: float = 1.0) -> None:
        self.add_node(left)
        self.add_node(right)
        self.links[frozenset((left, right))] = metric
        self.refresh()

    def drop_link(self, left: str, right: str) -> None:
        self.links.pop(frozenset((left, right)), None)

    def advance(self, seconds: float) -> None:
        self.clock.now += seconds

    def refresh(self) -> None:
        """One advertisement round: neighbors renew leases, then topology floods each component."""
        for pair, metric in self.links.items():
            left, right = sorted(pair)
            self.nodes[left].advertise_neighbor(right, lease_seconds=self.lease_seconds, metric=metric)
            self.nodes[right].advertise_neighbor(left, lease_seconds=self.lease_seconds, metric=metric)
        for node in self.nodes.values():
            for pair, metric in self.links.items():
                left, right = sorted(pair)
                if self._connected(node.node_id, left):
                    node.learn_link(left, right, metric=metric, lease_seconds=self.lease_seconds)

    def _connected(self, start: str, target: str) -> bool:
        seen, stack = {start}, [start]
        while stack:
            current = stack.pop()
            if current == target:
                return True
            for pair in self.links:
                if current in pair:
                    (other,) = pair - {current}
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
        return False

    def send(self, source: str, destination: str, payload: bytes, message_id: str) -> Delivery:
        """Route one packet hop by hop through the real links, honouring link failures."""
        trace: list[str] = []
        outcome: Outcome = self.nodes[source].send(destination, payload, message_id)
        current = source
        while True:
            if outcome.action is Action.DELIVER:
                packet = outcome.packet
                assert packet is not None
                trace.append(f"{current}: delivered")
                return Delivery(True, packet.path, payload=packet.payload, trace=trace)
            if outcome.action is Action.DROP:
                trace.append(f"{current}: dropped ({outcome.reason})")
                return Delivery(False, reason=outcome.reason, trace=trace)
            assert outcome.packet is not None and outcome.next_hop is not None
            if frozenset((current, outcome.next_hop)) not in self.links:
                trace.append(f"{current}: link to {outcome.next_hop} is down")
                return Delivery(False, reason="link down", trace=trace)
            trace.append(f"{current} -> {outcome.next_hop}")
            current = outcome.next_hop
            outcome = self.nodes[current].receive(outcome.packet)
