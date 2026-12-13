from wifi_mesh.mesh import MeshNode

# A -- B -- D is the lowest-cost path; A -- C -- D is a slower alternative.
a = MeshNode("A")
a.learn_link("A", "B", metric=1.0)
a.learn_link("B", "D", metric=1.0)
a.learn_link("A", "C", metric=2.0)
a.learn_link("C", "D", metric=2.0)

route = a.route_to("D")
print("No route" if route is None else f"Route: {' -> '.join(route.path)} (cost={route.metric})")
