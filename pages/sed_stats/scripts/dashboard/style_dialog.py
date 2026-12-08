"""
The Style… dialog: how one part of a graph looks — the whole graph, or one series of it.

It is the ordinary block dialog (`NodeDialog`) over the fields of `graph_style.settings_node`. A graph's
dialog opens it from the "Drawing order and style" table of its Options page, from the whole graph's row
or from a series' row. The rule is handed back for the graph's dialog to keep until it is saved.
"""
from antioch.dom import DOM

from . import graph_style
from .node_dialog import NodeDialog


class _Context:
    """What NodeDialog asks of its owner; a style has no inputs, so only the result matters."""
    single_input = True
    submit_label = "Apply"

    def __init__(self, dialog):
        self._dialog = dialog

    def choices(self, node, port, before=None):
        return []

    def type_of(self, source_id):
        return None

    def batch(self, source_id):
        return []

    def submit(self, key, opts, inputs, step_id=None):
        self._dialog._apply(opts)


class StyleDialog(NodeDialog):
    """
    Usage:
        dialog = StyleDialog()
        dialog.edit(rule, on_apply, "Style: the whole graph", attributes=["Depth"])
            # on_apply(rule) once Apply is pressed: the rule, or None where it changes nothing
    """

    def __init__(self):
        self._holder = {"attributes": []}
        self._on_apply = None
        super().__init__(graph_style.settings_node(self._holder))
        # choosing a colour adds its code to the list of a custom map's colours
        picker = self._widgets["add_color"][1]
        picker.on("change", lambda e: self._add_color())

    # ----------------------------------------------------------------- opening

    def edit(self, rule, on_apply, heading="Style", attributes=()):
        """
        Show the settings of one part, starting from its `rule` (None for none).

        Args:
            attributes: the other values its points carry, offered to colour by
        """
        self._on_apply = on_apply
        self._holder["attributes"] = list(attributes)
        self.modal.set_title(heading)
        DOM.add(self.modal.element)              # last in the page, so above the graph's dialog that opened it
        self.open(_Context(self))
        self._write({**graph_style.to_form(rule), "remove": False, "add_color": "#2a78d6"})
        self._refresh_visibility()
        self.wizard._show_panel(0)
        return self

    # ------------------------------------------------------------- the form

    def _add_color(self):
        """Put the colour picked on the end of the list of the custom map's colours."""
        text, picked = self._widgets["custom_colors"][1], self._widgets["add_color"][1].value
        held = [c for c in str(text.value or "").replace(";", ",").split(",") if c.strip()]
        text.value = ", ".join(held + [picked])

    # --------------------------------------------------------------- applying

    def _apply(self, opts):
        rule = {} if opts.get("remove") else graph_style.clean_rule(graph_style.from_form(opts))
        self._on_apply(rule or None)
