"""
Methods of the graph auto-layout, one module per method (see GraphLayout.Method in meshroom/ui/graph.py):
  - nodeOrder: rows filled in the order of the nodes,
  - chains: chains of connected nodes kept on the same row,
  - layered: layered layout ported from dagre.
The backdrops are not laid out: the "backdrops" module makes them follow the nodes they contain.

These modules have no Qt dependency so that their logic can be unit tested.
"""
