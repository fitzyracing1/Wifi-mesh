"""A small, deterministic mesh-routing layer independent of radio hardware."""

from __future__ import annotations

from dataclasses import dataclass
import time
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


class MeshNode:
    """Maintains expiring neighbors and computes loop-free routes from advertisements."""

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

    def advertise_neighbor(
        self, node_id: str, *, lease_seconds: float = 30.0, metric: float = 1.0
    ) -> None:
        if node_id == self.node_id or not node_id:
            raise ValueError("neighbor must be another named node")
        if lease_seconds <= 0 or metric <= 0:
            raise ValueError("lease_seconds and metric must be positive")
        self.neighbors[node_id] = Neighbor(node_id, self.clock() + lease_seconds, metric)
        self.topology.setdefault(self.node_id, {})[node_id] = metric
        self.topology.setdefault(node_id, {})[self.node_id] = metric

    def learn_link(self, left: str, right: str, *, metric: float = 1.0) -> None:
        """Import a link learned from a trusted topology advertisement."""
        if not left or not right or left == right or metric <= 0:
            raise ValueError("link endpoints must differ and metric must be positive")
        self.topology.setdefault(left, {})[right] = metric
        self.topology.setdefault(right, {})[left] = metric

    def expire(self) -> None:
        now = self.clock()
        expired = [key for key, value in self.neighbors.items() if value.expires_at <= now]
        for key in expired:
            del self.neighbors[key]
            self.topology.get(self.node_id, {}).pop(key, None)
            self.topology.get(key, {}).pop(self.node_id, None)
        self.seen = {key: expiry for key, expiry in self.seen.items() if expiry > now}

    def route_to(self, destination: str) -> Route | None:
        """Return the minimum-cost route using Dijkstra, bounded by max_hops."""
        if destination == self.node_id:
            return Route(destination, self.node_id, (self.node_id,), 0.0)
        distances: dict[str, float] = {self.node_id: 0.0}
        paths: dict[str, tuple[str, ...]] = {self.node_id: (self.node_id,)}
        pending = {self.node_id}
        while pending:
            current = min(pending, key=lambda node: distances[node])
            pending.remove(current)
            if current == destination:
                path = paths[current]
                if len(path) - 1 > self.max_hops:
                    return None
                return Route(destination, path[1], path, distances[current])
            for neighbor, weight in self.topology.get(current, {}).items():
                if neighbor in paths[current]:
                    continue
                candidate_path = paths[current] + (neighbor,)
                if len(candidate_path) - 1 > self.max_hops:
                    continue
                candidate = distances[current] + weight
                if candidate < distances.get(neighbor, float("inf")):
                    distances[neighbor] = candidate
                    paths[neighbor] = candidate_path
                    pending.add(neighbor)
        return None

    def originate(self, destination: str, payload: bytes, message_id: str) -> MeshPacket:
        if not message_id:
            raise ValueError("message_id must not be empty")
        return MeshPacket(message_id, self.node_id, destination, payload, self.max_hops, (self.node_id,))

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
