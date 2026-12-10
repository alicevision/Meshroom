"""
Backdrops of a graph laid out automatically: each backdrop follows the items it contains.

As in the Graph Editor, an item (node or backdrop) is contained in a backdrop when its rectangle lies fully inside
the one of the backdrop. Rectangles are (x, y, width, height) tuples.
"""


def _contains(outer, inner):
    """ Return whether the rectangle 'inner' lies fully inside the rectangle 'outer'. """
    return (outer[0] <= inner[0] and inner[0] + inner[2] <= outer[0] + outer[2] and
            outer[1] <= inner[1] and inner[1] + inner[3] <= outer[1] + outer[3])


def _boundingBox(rects):
    """ Return the bounding box of rectangles as (left, top, right, bottom). """
    return (min(x for x, _, _, _ in rects), min(y for _, y, _, _ in rects),
            max(x + width for x, _, width, _ in rects), max(y + height for _, y, _, height in rects))


def findContents(backdrops, rects):
    """
    Return the items contained in each backdrop.

    Args:
        backdrops (list): the backdrops.
        rects (dict): the rectangle of each item, backdrops included.

    Returns:
        dict: the items of each backdrop that contains some, from the smallest backdrop to the largest one.
    """
    ordered = sorted(backdrops, key=lambda backdrop: rects[backdrop][2] * rects[backdrop][3])
    contents = {}
    for index, backdrop in enumerate(ordered):
        # A backdrop only contains smaller backdrops, so that two backdrops never contain each other
        excluded = set(ordered[index:])
        items = [item for item, rect in rects.items() if item not in excluded and _contains(rects[backdrop], rect)]
        if items:
            contents[backdrop] = items
    return contents


def fitToContents(contents, rects, movedRects):
    """
    Return the rectangle of each backdrop to move or resize so that it still contains its items once some of them
    have moved, with the same margins around them.

    Args:
        contents (dict): the items of each backdrop before the move, as returned by findContents.
        rects (dict): the rectangle of each item before the move, backdrops included.
        movedRects (dict): the rectangle of the moved items after the move.
    """
    current = {**rects, **movedRects}
    fitted = {}
    # From the smallest backdrop to the largest one: a backdrop is fitted after the backdrops it contains
    for backdrop, items in contents.items():
        left, top, right, bottom = _boundingBox([rects[item] for item in items])
        newLeft, newTop, newRight, newBottom = _boundingBox([current[item] for item in items])
        x, y, width, height = rects[backdrop]
        rect = (x + newLeft - left, y + newTop - top,
                width + (newRight - newLeft) - (right - left), height + (newBottom - newTop) - (bottom - top))
        if rect != rects[backdrop]:
            current[backdrop] = fitted[backdrop] = rect
    return fitted
