"""Lists whose rows are put in order by dragging."""
from antioch.elements import Span

HANDLE_STYLE = {"cursor": "grab", "color": "#8a949e", "font-size": "16px", "line-height": "1",
                "padding": "0 2px", "user-select": "none", "flex": "none"}
_MARK = "2px solid #2a78d6"
_dragging = [None]            # (list's id, index) of the row being dragged


def handle():
    """The grip a row is dragged by."""
    return Span("⠿", title="Drag to reorder: the top of the list is drawn on top", style=dict(HANDLE_STYLE))


def make_sortable(rows, handles, on_move):
    """
    Let `rows` be reordered by dragging each one's `handle` onto another row.

    Args:
        rows: the row elements, in order
        handles: each row's `handle()`
        on_move: called with (from index, to index) when a row is dropped: it should move the item and
            draw the rows again. The row dropped on takes the dragged row's place, the way a list reorders
    """
    owner = id(rows)

    def clear():
        for row in rows:
            row._dom_element.style.borderTop = ""
            row._dom_element.style.borderBottom = ""

    for index, (row, grip) in enumerate(zip(rows, handles)):
        grip._dom_element.setAttribute("draggable", "true")

        def start(event, index=index, row=row):
            _dragging[0] = (owner, index)
            event.dataTransfer.effectAllowed = "move"
            event.dataTransfer.setData("text/plain", str(index))      # Firefox starts no drag without data
            event.dataTransfer.setDragImage(row._dom_element, 0, 0)

        def over(event, index=index):
            held = _dragging[0]
            if not held or held[0] != owner:
                return
            event.preventDefault()
            clear()
            below = held[1] < index
            rows[index]._dom_element.style.borderBottom = _MARK if below else ""
            rows[index]._dom_element.style.borderTop = "" if below else _MARK

        def drop(event, index=index):
            held, _dragging[0] = _dragging[0], None
            clear()
            if held and held[0] == owner:
                event.preventDefault()
                if held[1] != index:
                    on_move(held[1], index)

        def end(event):
            _dragging[0] = None
            clear()

        grip.on("dragstart", start)
        grip.on("dragend", end)
        row.on("dragover", over)
        row.on("drop", drop)


def moved(items, source, target):
    """`items` with the one at `source` taken out and put at `target`."""
    items = list(items)
    items.insert(target, items.pop(source))
    return items


def make_board(items, zones, on_move):
    """
    Let rows be dragged between sections, as well as within one.

    Args:
        items: [(key, row, handle), ...] every row of every section
        zones: [(zone, element), ...] the sections' own areas (a heading, an empty slot): dropping a row
            on one puts it at the end of that section
        on_move: called with (key, ("before", other key)) when a row is dropped on another row, or
            (key, ("end", zone)) when it is dropped on a section's area; it should move the item and
            draw the rows again
    """
    owner = id(items)

    def clear():
        for _, row, _ in items:
            row._dom_element.style.borderTop = ""
        for _, element in zones:
            element._dom_element.style.outline = ""

    def accepts(event):
        held = _dragging[0]
        if held and held[0] == owner:
            event.preventDefault()
            return True
        return False

    def finish(event, target):
        held, _dragging[0] = _dragging[0], None
        clear()
        if held and held[0] == owner:
            event.preventDefault()
            event.stopPropagation()
            if target != ("before", held[1]):
                on_move(held[1], target)

    for key, row, grip in items:
        grip._dom_element.setAttribute("draggable", "true")

        def start(event, key=key, row=row):
            _dragging[0] = (owner, key)
            event.dataTransfer.effectAllowed = "move"
            event.dataTransfer.setData("text/plain", str(key))
            event.dataTransfer.setDragImage(row._dom_element, 0, 0)

        def over(event, row=row):
            if accepts(event):
                clear()
                row._dom_element.style.borderTop = _MARK

        def end(event):
            _dragging[0] = None
            clear()

        grip.on("dragstart", start)
        grip.on("dragend", end)
        row.on("dragover", over)
        row.on("drop", lambda event, key=key: finish(event, ("before", key)))
    for zone, element in zones:
        def over_zone(event, element=element):
            if accepts(event):
                clear()
                element._dom_element.style.outline = _MARK

        element.on("dragover", over_zone)
        element.on("drop", lambda event, zone=zone: finish(event, ("end", zone)))


def placed(sections, key, target):
    """
    `sections` ({zone: [key, ...]}, in order) with `key` taken out of wherever it was and put where `target`
    says: ("before", another key) puts it just above that key, in that key's section; ("end", zone) at the
    end of a section. A zone that is not there yet is added after the others.
    """
    found = {zone: [k for k in keys if k != key] for zone, keys in sections.items()}
    kind, where = target
    if kind == "before":
        for keys in found.values():
            if where in keys:
                keys.insert(keys.index(where), key)
                break
        else:
            raise KeyError(where)
    else:
        found.setdefault(where, []).append(key)
    return found
