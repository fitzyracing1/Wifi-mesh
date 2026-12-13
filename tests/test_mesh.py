from wifi_mesh.mesh import MeshNode, MeshPacket


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_route_chooses_lowest_cost_and_no_loops():
    node = MeshNode("A")
    node.learn_link("A", "B", metric=1)
    node.learn_link("B", "D", metric=1)
    node.learn_link("A", "C", metric=3)
    node.learn_link("C", "D", metric=1)
    route = node.route_to("D")
    assert route is not None
    assert route.path == ("A", "B", "D")
    assert route.next_hop == "B"


def test_route_respects_hop_limit():
    node = MeshNode("A", max_hops=2)
    node.learn_link("A", "B")
    node.learn_link("B", "C")
    node.learn_link("C", "D")
    assert node.route_to("D") is None


def test_neighbor_expiry_removes_direct_link():
    clock = Clock()
    node = MeshNode("A", clock=clock)
    node.advertise_neighbor("B", lease_seconds=5)
    assert node.route_to("B") is not None
    clock.now += 6
    node.expire()
    assert node.route_to("B") is None


def test_forward_decrements_ttl_and_appends_path():
    node = MeshNode("B")
    packet = MeshPacket("m1", "A", "C", b"hello", 4, ("A",))
    forwarded = node.forward(packet)
    assert forwarded is not None
    assert forwarded.ttl == 3
    assert forwarded.path == ("A", "B")


def test_forward_suppresses_duplicate_and_path_loop():
    node = MeshNode("B")
    packet = MeshPacket("m1", "A", "C", b"x", 4, ("A",))
    assert node.forward(packet) is not None
    assert node.forward(packet) is None
    looping = MeshPacket("m2", "A", "C", b"x", 4, ("A", "C", "B"))
    assert node.forward(looping) is None


def test_forward_rejects_expired_ttl():
    node = MeshNode("B")
    packet = MeshPacket("m1", "A", "C", b"x", 1, ("A",))
    assert node.forward(packet) is None


# ---------------------------------------------------------------- new behaviour

from wifi_mesh import Action, Network  # noqa: E402


def test_hop_limit_prefers_costlier_path_that_fits():
    # Cheapest A->E path is 4 hops (cost 4); a 2-hop path costs 10. With max_hops=3 only the
    # costlier path is legal, and the router must find it instead of returning None.
    node = MeshNode("A", max_hops=3)
    for left, right in (("A", "B"), ("B", "C"), ("C", "D"), ("D", "E")):
        node.learn_link(left, right, metric=1)
    node.learn_link("A", "X", metric=5)
    node.learn_link("X", "E", metric=5)
    route = node.route_to("E")
    assert route is not None
    assert route.path == ("A", "X", "E")
    assert route.metric == 10


def test_route_is_deterministic_on_equal_cost_ties():
    node = MeshNode("A")
    node.learn_link("A", "C")
    node.learn_link("A", "B")
    node.learn_link("B", "D")
    node.learn_link("C", "D")
    assert node.route_to("D").path == ("A", "B", "D")


def test_learned_links_expire_and_refresh():
    clock = Clock()
    node = MeshNode("A", clock=clock)
    node.learn_link("B", "C", lease_seconds=10)
    node.learn_link("A", "B", lease_seconds=None)
    assert node.route_to("C") is not None
    clock.now += 11
    assert node.route_to("C") is None  # stale remote link gone
    assert node.route_to("B") is not None  # static link kept
    assert "C" not in node.topology  # no empty leftovers


def test_learn_link_refresh_extends_lease():
    clock = Clock()
    node = MeshNode("A", clock=clock)
    node.learn_link("A", "B", lease_seconds=None)
    node.learn_link("B", "C", lease_seconds=10)
    clock.now += 8
    node.learn_link("B", "C", lease_seconds=10)
    clock.now += 8
    assert node.route_to("C") is not None


def test_receive_delivers_at_destination_even_on_last_ttl():
    node = MeshNode("C")
    outcome = node.receive(MeshPacket("m1", "A", "C", b"hi", 1, ("A", "B")))
    assert outcome.action is Action.DELIVER
    assert outcome.packet.path == ("A", "B", "C")
    assert node.receive(MeshPacket("m1", "A", "C", b"hi", 1, ("A", "B"))).reason == "duplicate"


def test_receive_forwards_with_next_hop_and_drops_without_route():
    node = MeshNode("B")
    node.learn_link("B", "C")
    out = node.receive(MeshPacket("m1", "A", "C", b"x", 5, ("A",)))
    assert out.action is Action.FORWARD and out.next_hop == "C"
    assert out.packet.ttl == 4 and out.packet.path == ("A", "B")
    lost = node.receive(MeshPacket("m2", "A", "Z", b"x", 5, ("A",)))
    assert lost.action is Action.DROP and lost.reason == "no route"


def test_receive_drops_exhausted_ttl_when_not_destination():
    node = MeshNode("B")
    node.learn_link("B", "C")
    out = node.receive(MeshPacket("m1", "A", "C", b"x", 1, ("A",)))
    assert out.action is Action.DROP and out.reason == "ttl exhausted"


def test_max_hops_path_is_delivered_end_to_end():
    net = Network(max_hops=4)
    names = ["N0", "N1", "N2", "N3", "N4"]
    for left, right in zip(names, names[1:]):
        net.add_link(left, right)
    result = net.send("N0", "N4", b"far", "m1")
    assert result.delivered and result.hops == tuple(names)
    # One hop beyond the limit is unroutable.
    net.add_link("N4", "N5")
    assert not net.send("N0", "N5", b"too far", "m2").delivered


def test_network_delivery_duplicate_and_reroute_after_failure():
    net = Network()
    net.add_link("A", "B", 1)
    net.add_link("B", "D", 1)
    net.add_link("A", "C", 2)
    net.add_link("C", "D", 2)
    first = net.send("A", "D", b"hello", "m1")
    assert first.delivered and first.hops == ("A", "B", "D") and first.payload == b"hello"
    net.drop_link("B", "D")
    net.advance(31)
    net.refresh()
    second = net.send("A", "D", b"again", "m2")
    assert second.delivered and second.hops == ("A", "C", "D")


def test_network_reports_unreachable_and_link_down():
    net = Network()
    net.add_link("A", "B")
    net.add_node("Z")
    assert net.send("A", "Z", b"x", "m1").reason == "no route"
    net.drop_link("A", "B")  # stale route still believed until leases lapse
    assert net.send("A", "B", b"x", "m2").reason == "link down"


def test_send_to_self_is_local_delivery():
    out = MeshNode("A").send("A", b"x", "m1")
    assert out.action is Action.DELIVER
