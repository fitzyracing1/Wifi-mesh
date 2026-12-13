from wifi_mesh import Network

# A -- B -- D is the lowest-cost path; A -- C -- D is a slower alternative.
net = Network()
net.add_link("A", "B", 1.0)
net.add_link("B", "D", 1.0)
net.add_link("A", "C", 2.0)
net.add_link("C", "D", 2.0)

route = net.nodes["A"].route_to("D")
print("No route" if route is None else f"Route: {' -> '.join(route.path)} (cost={route.metric})")

result = net.send("A", "D", b"hello", "m1")
print("Delivered via", " -> ".join(result.hops), "|", result.payload.decode())

# Break B--D: after the leases lapse and routes refresh, traffic reroutes through C.
net.drop_link("B", "D")
net.advance(31)
net.refresh()
result = net.send("A", "D", b"again", "m2")
print("After failure:", " -> ".join(result.hops) if result.delivered else result.reason)
