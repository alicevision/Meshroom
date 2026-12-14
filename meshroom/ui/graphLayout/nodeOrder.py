"""
Rows of the nodes of a graph whose nodes are already assigned to columns, for the graph auto-layout.

Each column is filled from top to bottom, in the order of the nodes.
"""

from collections import Counter


def computeRows(nodes, columns):
    """
    Return the row of each node, starting from 0.

    Args:
        nodes (list): the nodes to lay out.
        columns (dict): the column of each node.
    """
    rows, filled = {}, Counter()
    for node in nodes:
        rows[node] = filled[columns[node]]
        filled[columns[node]] += 1
    return rows
