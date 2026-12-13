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
