"""A small, deterministic mesh-routing layer independent of radio hardware."""

from __future__ import annotations

import heapq
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable


@dataclass(frozen=True)
class Neighbor:
    node_id: str
    expires_at: float
    metric: float = 1.0


@dataclass(frozen=True)
class Route:
    destination: str
    next_hop: str
    path: tuple[str, ...]
    metric: float


@dataclass(frozen=True)
class MeshPacket:
    message_id: str
    source: str
    destination: str
    payload: bytes
    ttl: int
    path: tuple[str, ...] = ()


class Action(Enum):
    DELIVER = "deliver"
    FORWARD = "forward"
    DROP = "drop"


@dataclass(frozen=True)
class Outcome:
    """What a node decided to do with a packet."""

    action: Action
    packet: MeshPacket | None = None
    next_hop: str | None = None
    reason: str = ""


def _pair(left: str, right: str) -> frozenset[str]:
    return frozenset((left, right))


class MeshNode:
    """Maintains expiring links and computes loop-free routes from advertisements."""

    def __init__(
        self,
        node_id: str,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_hops: int = 16,
        duplicate_ttl: float = 120.0,
    ) -> None:
        if not node_id:
            raise ValueError("node_id must not be empty")
        if max_hops < 1:
            raise ValueError("max_hops must be at least 1")
        self.node_id = node_id
        self.clock = clock
        self.max_hops = max_hops
        self.duplicate_ttl = duplicate_ttl
        self.neighbors: dict[str, Neighbor] = {}
        self.topology: dict[str, dict[str, float]] = {}
        self.seen: dict[str, float] = {}
        # Expiry for links learned from remote advertisements (None = static, never expires).
        self._learned_expiry: dict[frozenset[str], float | None] = {}

    # ------------------------------------------------------------------ topology

    def _set_link(self, left: str, right: str, metric: float) -> None:
        self.topology.setdefault(left, {})[right] = metric
        self.topology.setdefault(right, {})[left] = metric

    def _remove_link(self, left: str, right: str) -> None:
        for a, b in ((left, right), (right, left)):
            peers = self.topology.get(a)
            if peers is None:
                continue
            peers.pop(b, None)
            if not peers:
                del self.topology[a]

    def advertise_neighbor(
        self, node_id: str, *, lease_seconds: float = 30.0, metric: float = 1.0
    ) -> None:
        if node_id == self.node_id or not node_id:
            raise ValueError("neighbor must be another named node")
        if lease_seconds <= 0 or metric <= 0:
            raise ValueError("lease_seconds and metric must be positive")
        self.neighbors[node_id] = Neighbor(node_id, self.clock() + lease_seconds, metric)
        # The direct-neighbor lease now owns this link's lifetime.
        self._learned_expiry.pop(_pair(self.node_id, node_id), None)
        self._set_link(self.node_id, node_id, metric)

    def learn_link(
        self,
        left: str,
        right: str,
        *,
        metric: float = 1.0,
        lease_seconds: float | None = 60.0,
    ) -> None:
        """Import a link learned from a trusted topology advertisement.

        Learned links expire after ``lease_seconds`` unless refreshed. Pass ``None`` for a
        static link that never expires.
        """
        if not left or not right or left == right or metric <= 0:
            raise ValueError("link endpoints must differ and metric must be positive")
        if lease_seconds is not None and lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive or None")
        key = _pair(left, right)
        if self.node_id in key and (key - {self.node_id}) <= self.neighbors.keys():
            # A live direct-neighbor lease already governs this link's lifetime.
            self._set_link(left, right, metric)
            return
        self._set_link(left, right, metric)
        self._learned_expiry[key] = None if lease_seconds is None else self.clock() + lease_seconds

    def expire(self) -> None:
        now = self.clock()
        for key in [k for k, v in self.neighbors.items() if v.expires_at <= now]:
            del self.neighbors[key]
            self._remove_link(self.node_id, key)
        for pair, expiry in list(self._learned_expiry.items()):
            if expiry is not None and expiry <= now:
                del self._learned_expiry[pair]
                left, right = tuple(pair)
                self._remove_link(left, right)
        self.seen = {key: expiry for key, expiry in self.seen.items() if expiry > now}

    # ------------------------------------------------------------------- routing

    def route_to(self, destination: str) -> Route | None:
        """Return the minimum-cost loop-free route using at most ``max_hops`` hops.

        Search state is (node, hop count), so a slightly costlier path that fits inside the
        hop limit is never discarded in favour of a cheaper path that does not.
        """
        self.expire()
        if destination == self.node_id:
            return Route(destination, self.node_id, (self.node_id,), 0.0)
        best: dict[tuple[str, int], float] = {(self.node_id, 0): 0.0}
        heap: list[tuple[float, int, tuple[str, ...]]] = [(0.0, 0, (self.node_id,))]
        while heap:
            cost, hops, path = heapq.heappop(heap)
            node = path[-1]
            if cost > best.get((node, hops), float("inf")):
                continue
            if node == destination:
                return Route(destination, path[1], path, cost)
            if hops >= self.max_hops:
                continue
            for peer, weight in sorted(self.topology.get(node, {}).items()):
                if peer in path:
                    continue
                candidate = cost + weight
                if candidate < best.get((peer, hops + 1), float("inf")):
                    best[(peer, hops + 1)] = candidate
                    heapq.heappush(heap, (candidate, hops + 1, path + (peer,)))
        return None

    # ---------------------------------------------------------------- forwarding

    def originate(self, destination: str, payload: bytes, message_id: str) -> MeshPacket:
        if not message_id:
            raise ValueError("message_id must not be empty")
        return MeshPacket(
            message_id, self.node_id, destination, payload, self.max_hops, (self.node_id,)
        )

    def send(self, destination: str, payload: bytes, message_id: str) -> Outcome:
        """Originate a packet and pick its first hop."""
        packet = self.originate(destination, payload, message_id)
        if destination == self.node_id:
            return Outcome(Action.DELIVER, packet, reason="local")
        route = self.route_to(destination)
        if route is None:
            return Outcome(Action.DROP, packet, reason="no route")
        self.seen[message_id] = self.clock() + self.duplicate_ttl
        return Outcome(Action.FORWARD, packet, route.next_hop)

    def forward(self, packet: MeshPacket) -> MeshPacket | None:
        """Accept a packet for forwarding, suppress duplicates, and decrement TTL."""
        self.expire()
        if packet.message_id in self.seen or self.node_id in packet.path:
            return None
        if packet.ttl <= 1 or len(packet.path) >= self.max_hops + 1:
            return None
        self.seen[packet.message_id] = self.clock() + self.duplicate_ttl
        return MeshPacket(
            packet.message_id,
            packet.source,
            packet.destination,
            packet.payload,
            packet.ttl - 1,
            packet.path + (self.node_id,),
        )

    def receive(self, packet: MeshPacket) -> Outcome:
        """Handle a packet arriving from a neighbor: deliver, forward, or drop.

        Delivery is checked before TTL, so a packet that spends its last hop reaching this
        node is still delivered; only *relaying* needs spare TTL.
        """
        self.expire()
        if packet.message_id in self.seen:
            return Outcome(Action.DROP, reason="duplicate")
        if self.node_id in packet.path:
            return Outcome(Action.DROP, reason="loop")
        if packet.destination == self.node_id:
            self.seen[packet.message_id] = self.clock() + self.duplicate_ttl
            arrived = MeshPacket(
                packet.message_id,
                packet.source,
                packet.destination,
                packet.payload,
                packet.ttl,
                packet.path + (self.node_id,),
            )
            return Outcome(Action.DELIVER, arrived)
        if packet.ttl <= 1 or len(packet.path) >= self.max_hops + 1:
            return Outcome(Action.DROP, reason="ttl exhausted")
        route = self.route_to(packet.destination)
        if route is None:
            return Outcome(Action.DROP, reason="no route")
        if route.next_hop in packet.path:
            return Outcome(Action.DROP, reason="loop")
        relayed = self.forward(packet)
        if relayed is None:  # defensive: forward() applies the same checks
            return Outcome(Action.DROP, reason="rejected")
        return Outcome(Action.FORWARD, relayed, route.next_hop)
