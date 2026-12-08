"""
The dialog that adds a node to the workflow, or edits one already there.

Nothing in it is specific to a node: it is built from the node's ports and
option `Field`s. The inputs panel wires each port to a source; the data and
option panels follow, and their choices — which columns, which samples — are
drawn from whatever the first input will deliver, so a step after a Grain PCA
offers PC1 and PC2 and a Mixture offers the samples its Distribution kept.
"""
import re

from antioch.dom import DOM
from antioch.elements import Button, Div, Input, Option, P, Select, Span
from antioch.event import when
from antioch.macros import Modal

from ui_lib import (
    CheckboxGroup, Wizard, WizardPanel, handle, labeled, make_board, make_sortable, moved, placed,
)
from workflow_lib import POINTS, POLYGON

from .nodes import (
    CHECKBOX, COLOR, DATA_PAGE, DIMENSION, DIMENSIONS, NUMBER, OPTIONS_PAGE, SAMPLE,
    SAMPLES, SELECT, TEXT, Context, context_of, likely_column,
)
from . import graph_style
from .combine import unique_names
from .ports import ADD_STYLE, MUTED, PortEditor

MODAL_STYLE = {"max-width": "760px", "width": "92vw", "min-width": "0"}
NOTE_STYLE = {"color": "#555", "font-size": "13px", "margin": "0 0 14px 0"}
STYLE_ROW = {"display": "flex", "align-items": "center", "gap": "10px", "margin-bottom": "6px"}


class NodeDialog:
    """
    Usage:
        dialog = NodeDialog(node)
        dialog.open(context)                 # add a step
        dialog.open(context, step=step)      # edit one

    `context` supplies what the dialog cannot know:
        choices(node, port, before)  -> [(source id, label)] the port could read
        batch(source id)             -> the batch it would receive
        type_of(source id)           -> its data type
        submit(node key, opts, inputs, step id or None)
    """

    def __init__(self, node):
        self.node = node
        self._context = None
        self._data = Context()
        self._step = None
        self._widgets = {}      # field key -> (row, control, field)
        self._ports = {}        # port name -> PortEditor
        self._port_rows = {}
        self._port_labeled = {}
        self._styled = graph_style.can_style(node)       # a graph that draws a plot has its look set here
        self._style_box = Div()
        self._style_rules = {}                           # held until the dialog is saved
        self._legend_order = []                          # source ids, once the legend has been put in an order
        self._was_stacked = False
        self._panels = []                                # stacked layout: [[source id, ...], ...] panel by panel
        self._legend_hidden = set()                      # source ids left out of the legend
        self._legend_position = ""                       # "", "side" or "bottom"
        self._choices = {}                               # port name -> {source id: label}
        self._title = Input("text", placeholder=f"e.g. {node.label} of …",
                            style={"width": "260px"})

        panels = self._build_panels()
        self.wizard = Wizard(submit_text="Add to workflow", panels=panels)
        self.wizard.element.style.update({
            "margin-top": "0", "border": "none", "border-radius": "0"})

        @when(self.wizard.events.submit)
        def on_submit(sender, *args):
            self._submit()

        self.modal = Modal(title=node.label, modal_style=MODAL_STYLE)
        self.modal.set_content(self.wizard.element)
        DOM.add(self.modal.element)

    # ------------------------------------------------------------ construction

    def _build_panels(self):
        node = self.node
        inputs = Div()
        if node.description:
            inputs.add(P(node.description, style=dict(NOTE_STYLE)))
        for port in node.spec.ports:
            holder = Div()
            self._port_rows[port.name] = holder
            # an optional input's hint is what says what it is for, so it stays on the page; the rest are tooltips
            row = labeled(port.label or port.name, holder, port.hint or None, visible=port.optional)
            self._port_labeled[port.name] = row
            inputs.add(row)
        inputs.add(labeled("Title", self._title, "Optional; names the step and its card"))

        pages = {DATA_PAGE: [], OPTIONS_PAGE: []}
        for f in node.fields:
            control = self._control(f)
            row = labeled(f.label, control.element if hasattr(control, "element")
                          else control, f.hint or None)
            self._widgets[f.key] = (row, control, f)
            pages.setdefault(f.page, []).append(row)

        if self._styled:
            pages[OPTIONS_PAGE].insert(0, self._style_box)           # first: it is what most opens this page for
        panels = ([WizardPanel("Inputs", inputs)]
                  if getattr(node, "inputs_page", True) else [])
        if pages[DATA_PAGE]:
            panels.append(WizardPanel("Data", Div(*pages[DATA_PAGE])))
        if pages[OPTIONS_PAGE]:
            panels.append(WizardPanel("Options", Div(*pages[OPTIONS_PAGE])))
        for page, rows in pages.items():
            if page not in (DATA_PAGE, OPTIONS_PAGE) and rows:
                panels.append(WizardPanel(page, Div(*rows)))
        return panels

    def _control(self, f):
        if f.kind == SELECT:
            select = Select()
            select.on('change', lambda e: self._refresh_visibility())
            return select
        if f.kind in (DIMENSION, SAMPLE):
            return Select()
        if f.kind == CHECKBOX:
            box = Input("checkbox")
            box._dom_element.checked = bool(f.default)
            box.on('change', lambda e: self._refresh_visibility())
            return box
        if f.kind == NUMBER:
            return Input("number", placeholder="auto", style={"width": "90px"},
                         **({"step": "any"} if f.signed else {}))
        if f.kind == TEXT:
            return Input("text", style={"width": "320px"})
        if f.kind == COLOR:
            box = Input("color", style={"width": "60px", "height": "32px", "padding": "1px"})
            box.value = f.default or "#2a78d6"
            return box
        if f.kind == DIMENSIONS:
            return CheckboxGroup(all_checked=False,
                                 empty_text="No dimensions in this input",
                                 on_change=lambda values: self._refresh_visibility())
        if f.kind == SAMPLES:
            return CheckboxGroup(all_checked=not f.unchecked,
                                 empty_text="No samples in this input",
                                 on_change=lambda values: self._refresh_visibility())
        raise ValueError(f"Unknown field kind '{f.kind}'")

    # --------------------------------------------------------------- opening

    def open(self, context, step=None, preset=None):
        """
        Show the dialog to add a step, or to edit `step`.

        `preset` is a source id to start the first port that can read it on,
        instead of the usual default.
        """
        self._context = context
        self._step = step
        self.wizard.set_status("")
        self.wizard.set_submit_text(
            "Save changes" if step else getattr(context, "submit_label", "Add to workflow"))
        # Run on the spreadsheet alone, there is nothing to choose to read.
        hide = getattr(context, "single_input", False)
        for row in self._port_labeled.values():
            row.style.display = "none" if hide else "block"
        # a title given to the step by other means (a saved project's) is kept when the dialog saves
        named = (step.options.get("title") or (step.title if step.title != self.node.label else "")) if step else ""
        self._title.value = named

        self._style_rules = ({k: dict(v) for k, v in ((step.options or {}).get("style") or {}).items()}
                             if step else {})
        legend = (step.options.get("legend") or {}) if step else {}
        self._legend_order = [s for s in legend.get("order") or []]
        self._panels = [list(p) for p in ((step.options.get("panels") if step else None) or [])]
        self._legend_hidden = set(legend.get("hidden") or [])
        self._legend_position = legend.get("position") or ""
        for key, rule in self._style_rules.items():              # a legend setting made on a Style… before
            if rule.pop("legend", "") == "hide" and key.startswith(graph_style.STEP):
                self._legend_hidden.add(key[len(graph_style.STEP):])
        before = step.id if step else None
        preset_kind = context.type_of(preset) if preset else None
        for port in self.node.spec.ports:
            choices = context.choices(self.node, port, before)
            self._choices[port.name] = dict(choices)
            chosen = step.inputs.get(port.name) if step else None
            if (preset and not step and port.accepts(preset_kind)
                    and preset in [source for source, _ in choices]):
                chosen, preset = [preset], None       # used: later ports take their defaults
            editor = PortEditor(
                port, choices, chosen, on_change=lambda ids: self._rewired(),
                empty_text=self._nothing_to_read(port))
            self._ports[port.name] = editor
            holder = self._port_rows[port.name]
            holder._dom_element.innerHTML = ""
            holder.add(editor.element)

        # A new block starts clean — it is a fresh piece, not the last one
        # reused — while editing shows the step's own values.
        self._reset()
        self._refresh_data()
        if step:
            self._write(step.options)
        self._refresh_visibility()
        self._show_styles()
        self.wizard._show_panel(0)
        self.modal.open()
        return self

    def _reset(self):
        """Put every control back to its starting state."""
        for _, control, f in self._widgets.values():
            if f.kind == SAMPLES:
                control.set_all(not f.unchecked)
            elif f.kind == DIMENSIONS:
                control.set_all(False)
            elif f.kind == CHECKBOX:
                control._dom_element.checked = bool(f.default)
            elif f.kind in (NUMBER, TEXT, COLOR):
                # A field's default is shown, so the dialog says what will be used (and a block
                # with typed-in numbers, like the Thiem drawdown, opens ready to run)
                control.value = _shown(f.default)
            else:
                control.clear()      # refilled, on its default, with the data

    @staticmethod
    def _nothing_to_read(port):
        from workflow_lib import TYPE_LABELS
        kinds = " or ".join(TYPE_LABELS[t].lower() for t in port.types)
        if port.optional:
            return f"Optional. No step produces {kinds} yet; add one to choose it here."
        return f"Nothing to connect: add a step that produces {kinds} first."

    # ------------------------------------------------------------- the data

    def _rewired(self):
        self._refresh_data()
        self._refresh_visibility()
        self._show_styles()

    # ----------------------------------------------------------------- style

    def _series(self):
        """[(style key, label)] of each points or lines input wired in, in the order wired."""
        found = []
        for port in self.node.spec.ports:
            editor = self._ports.get(port.name)
            for source in (editor.sources() if editor else []):
                key = graph_style.STEP + source
                if self._context.type_of(source) in (POINTS, POLYGON) and key not in dict(found):
                    label = self._choices.get(port.name, {}).get(source, source)
                    found.append((key, re.sub(r"\s*\((?:points|polygon|table|matrix)\)$", "", label)))
        return found

    def _show_styles(self):
        """
        The graph's items in one table, "Drawing order and style": each series from the top of the legend
        (and so the top of the drawing) down, with a grip to move it, a tick for its legend entry and its
        Style… button, then the whole graph. Below it, where the legend stands.
        """
        if not self._styled:
            return
        box = self._style_box
        box._dom_element.innerHTML = ""
        box.add(Div("Drawing order and style", style={"font-weight": "600", "margin": "0 0 8px 0"}))

        def style_button(on_click, marked):
            button = Button("Style… •" if marked else "Style…", style={**ADD_STYLE, "white-space": "nowrap", "flex": "none"})
            button.on_click(lambda e: on_click())
            return button

        def name_of(label):
            return Span(label, style={"flex": "1", "min-width": "0", "overflow-wrap": "anywhere"})

        series = self._series()
        entries = self._legend_rows(series)

        def item_row(source, label):
            key = graph_style.STEP + source
            row, grip = Div(style=dict(STYLE_ROW)), handle()
            shown = Input("checkbox")
            shown._dom_element.checked = source not in self._legend_hidden
            shown._dom_element.title = "Show in the legend"
            shown.on("change", lambda e, s=source, tick=shown: self._legend_shown(s, tick._dom_element.checked))
            for part in (grip, shown, name_of(label)):
                row.add(part)
            row.add(style_button(lambda key=key, label=label: self._style_one(key, label),
                                 bool(self._style_rules.get(key))))
            return row, grip

        if self._stacked() and entries:
            self._show_panels(box, entries, item_row)
        else:
            rows, grips = [], []
            for source, label in entries:
                row, grip = item_row(source, label)
                rows.append(row)
                grips.append(grip)
                box.add(row)
            if len(rows) > 1:
                sources = [src for src, _ in entries]
                make_sortable(rows, grips, lambda a, b: self._legend_moved(moved(sources, a, b)))
        if not series:
            box.add(P("Wire points or lines into the graph (on the Inputs page) to list them here.",
                      style=dict(MUTED)))
        whole = Div(Div(style={"width": "47px", "flex": "none", "margin-right": "-10px"}),
                    name_of("The whole graph"), style=dict(STYLE_ROW))
        whole.add(style_button(self._style_whole,
                               any(self._style_rules.get(key) for key in graph_style.KIND_TARGETS)))
        box.add(whole)
        box.add(Div(style={"border-bottom": "1px solid #e9ecef", "margin": "12px 0 16px 0"}))

        where = Select()
        for value, label in graph_style.LEGEND_POSITIONS.items():
            where.add(Option(label, value=value))
        where.value = self._legend_position
        where.on("change", lambda e: setattr(self, "_legend_position", where.value))
        box.add(labeled("Legend", where))

    def _stacked(self):
        """Whether the graph being set is a scatterplot laid out as stacked panels."""
        entry = self._widgets.get("layout")
        return bool(self._styled and self.node.key == "scatter" and entry and entry[1].value == "stack")

    def _panel_state(self):
        """({zone: [source, ...]}: the panels in order, each as the user put it, then "every": the series
        in no panel, in legend order)."""
        wired = [s for s, _ in self._legend_rows(self._series())]
        panels = [[s for s in panel if s in wired] for panel in self._panels]
        sections = {i: panel for i, panel in enumerate(p for p in panels if p)}
        placed_already = {s for panel in sections.values() for s in panel}
        sections["every"] = [s for s in wired if s not in placed_already]
        return sections

    def _show_panels(self, box, entries, item_row):
        """The items under the panels they are drawn in: drag a row to another panel (or to the slot at the
        bottom to start a new one); series in none are drawn in every panel."""
        names = dict(entries)
        sections = self._panel_state()
        items, zones = [], []

        def heading(text, zone, hint):
            head = Div(text, style={"font-size": "12px", "font-weight": "600", "color": "#495057",
                                    "margin": "10px 0 4px 0", "padding": "2px 4px", "border-radius": "3px",
                                    "background": "#f1f3f5"})
            head._dom_element.title = hint
            box.add(head)
            zones.append((zone, head))

        for zone, sources in sections.items():
            if zone == "every" and not sources:
                continue
            heading(f"Panel {zone + 1}" if zone != "every" else
                    ("In every panel" if len(sections) > 1 else "Panels: one for each Y dimension, or drag a series below"),
                    zone, "Drop a series here to put it at the end of this panel")
            for source in sources:
                row, grip = item_row(source, names[source])
                items.append((source, row, grip))
                box.add(row)
        slot = Div("Drag a series here to start a new panel",
                   style={"font-size": "12px", "color": "#6c757d", "text-align": "center", "padding": "6px",
                          "margin": "10px 0 4px 0", "border": "1px dashed #ced4da", "border-radius": "3px"})
        box.add(slot)
        zones.append(("new", slot))
        make_board(items, zones, self._panel_moved)

    def _panel_moved(self, key, target):
        sections = placed(self._panel_state(), key, target)
        order = [z for z in sections if z not in ("every", "new")]
        panels = [sections[z] for z in order] + ([sections["new"]] if sections.get("new") else [])
        self._panels = [panel for panel in panels if panel]
        self._legend_order = [s for panel in self._panels for s in panel] + sections["every"]
        self._show_styles()

    def _kept_panels(self):
        """The panels to save, or None for none (outside a stacked layout, or while nothing has been put in one)."""
        if not self._stacked():
            return None
        sections = self._panel_state()
        panels = [sections[z] for z in sections if z != "every" and sections[z]]
        return panels or None

    def _legend_rows(self, series):
        """[(source id, label)] in the order the legend lists them: as put in order, then as wired."""
        by_source = {key[len(graph_style.STEP):]: label for key, label in series}
        order = [s for s in self._legend_order if s in by_source]
        order += [s for s in by_source if s not in order]
        return [(s, _entry_name(by_source[s])) for s in order]

    def _legend_shown(self, source, shown):
        (self._legend_hidden.discard if shown else self._legend_hidden.add)(source)

    def _legend_moved(self, order):
        self._legend_order = order
        self._show_styles()

    def _kept_legend(self):
        """The legend settings to save, or None while it is left as the graph draws it."""
        wired = [key[len(graph_style.STEP):] for key, _ in self._series()]
        order = [s for s, _ in self._legend_rows(self._series())]
        hidden = [s for s in wired if s in self._legend_hidden]
        if not hidden and order == wired and not self._legend_position:
            return None
        found = {"order": order, "hidden": hidden}
        if self._legend_position:
            found["position"] = self._legend_position
        return found

    @staticmethod
    def _style_dialog():
        from .style_dialog import StyleDialog
        if not hasattr(NodeDialog, "_shared_style"):
            NodeDialog._shared_style = StyleDialog()
        return NodeDialog._shared_style

    def _attributes(self, sources):
        """The other values the points of these wired-in sources carry, to colour by."""
        found = []
        for source in sources:
            try:
                layers = self._context.batch(source)
            except Exception:
                continue
            found += [a for layer in layers for a in getattr(layer, "extras", {}) or {}]
        return list(dict.fromkeys(found))

    def _style_whole(self):
        kinds = list(graph_style.KIND_TARGETS)
        sources = [key[len(graph_style.STEP):] for key, _ in self._series()]
        self._style_dialog().edit(
            self._style_rules.get("all"), lambda rule: self._styled_with(kinds, {"all": rule} if rule else {}),
            f"Style: the whole {self.node.label.lower()}", self._attributes(sources))

    def _style_one(self, key, label):
        self._style_dialog().edit(
            self._style_rules.get(key), lambda rule: self._styled_with([key], {key: rule} if rule else {}),
            f"Style: {label}", self._attributes([key[len(graph_style.STEP):]]))

    def _styled_with(self, keys, rules):
        """Keep what the Style… dialog gave for `keys` (a part left without settings is cleared)."""
        for key in keys:
            self._style_rules.pop(key, None)
        self._style_rules.update(rules)
        self._show_styles()

    def _kept_styles(self):
        """The rules to save: the graph's parts, and those of the series still wired in."""
        wired = {key for key, _ in self._series()}
        return {k: v for k, v in self._style_rules.items()
                if v and (k in graph_style.KIND_TARGETS or k in wired)}

    def _first_port_with_sources(self):
        for port in self.node.spec.ports:
            editor = self._ports.get(port.name)
            if editor and editor.sources():
                return port, editor.sources()
        return None, []

    def _describe_inputs(self):
        """
        What the first input delivers. A port wired to several sources offers the
        samples of all of them, named as `combine` will name them.
        """
        _, sources = self._first_port_with_sources()
        if not sources:
            return Context()
        parts = [context_of(self._context.type_of(s), self._context.batch(s))
                 for s in sources]
        merged = parts[0]
        if len(parts) > 1:
            merged.samples = [name for names in unique_names([p.samples for p in parts])
                              for name in names]
        return merged

    def _refresh_data(self):
        """Offer the columns and samples of whatever the first input delivers."""
        self.wizard.set_status("")
        try:
            self._data = self._describe_inputs()
        except Exception as error:
            self._data = Context()
            self.wizard.set_status(f"Could not prepare that input: {error}")

        data = self._data
        for _, control, f in self._widgets.values():
            if f.kind == SAMPLES:
                control.set_options(list(data.samples))
            elif f.kind in (DIMENSIONS, DIMENSION):
                usable = [d for d in data.dimensions
                          if not f.numeric_only or d in data.numeric
                          or (f.dates and d in data.dates)]
                if f.kind == DIMENSIONS:
                    control.set_options(usable)
                else:
                    _fill(control, {d: d for d in usable}, nth=f.nth,
                          default=likely_column(usable, f.like) if f.like else None,
                          empty="No dimensions in this input")
            elif f.kind == SAMPLE:
                _fill(control, {s: s for s in data.samples},
                      empty="No samples in this input")
            elif f.kind == SELECT:
                self._fill_select(control, f, data)

    def _fill_select(self, control, f, data):
        """Fill a SELECT from its field; a `dynamic` one sees the current options."""
        if callable(f.choices):
            choices = f.choices(data, self.read()) if f.dynamic else f.choices(data)
        else:
            choices = f.choices
        _fill(control, {str(k): v for k, v in choices.items()},
              default=None if f.default is None else str(f.default))

    # ------------------------------------------------------------ the values

    def read(self):
        """The options as the dialog stands, keyed like a step's saved options."""
        opts = {"title": self._title.value.strip()}
        for key, (_, control, f) in self._widgets.items():
            if f.kind in (SAMPLES, DIMENSIONS):
                opts[key] = control.values()
            elif f.kind == CHECKBOX:
                opts[key] = bool(control._dom_element.checked)
            elif f.kind == NUMBER:
                opts[key] = _number(control.value) if f.signed else _positive(control.value)
            elif f.kind in (TEXT, COLOR):
                opts[key] = control.value.strip() or None
            else:
                value = control.value or None
                opts[key] = f.cast(value) if (f.cast and value is not None) else value
        return opts

    def _write(self, opts):
        """Put saved options back into the controls, for editing."""
        for key, (_, control, f) in self._widgets.items():
            if key not in opts:
                continue
            value = opts[key]
            if f.kind in (SAMPLES, DIMENSIONS):
                _check_only(control, value)
            elif f.kind == CHECKBOX:
                control._dom_element.checked = bool(value)
            elif f.kind in (NUMBER, TEXT, COLOR):
                control.value = "" if value is None else str(value)
            elif value is not None:
                control.value = str(value)

    def _refresh_visibility(self):
        """Show a field only while its `when` holds for the options chosen."""
        opts = self.read()
        for _, (row, control, f) in self._widgets.items():
            row.style.display = "block" if (not f.when or f.when(opts)) else "none"
            if f.dynamic and f.kind == SELECT:
                self._fill_select(control, f, self._data)
        if self._styled and self._stacked() != self._was_stacked:      # the table is by panel in a stacked layout
            self._was_stacked = self._stacked()
            self._show_styles()

    # ---------------------------------------------------------------- submit

    def _submit(self):
        node = self.node
        inputs = {}
        for port in node.spec.ports:
            ids = self._ports[port.name].sources()
            if not ids and not port.optional:
                self.wizard.set_status(
                    f"'{port.label or port.name}' has nothing connected.")
                return
            inputs[port.name] = ids
        opts = self.read()
        if self._step:      # options the dialog has no field for (a built-in tool's) are kept as they were
            opts = {**{k: v for k, v in self._step.options.items()
                       if k not in self._widgets and k not in ("title", "style", "legend", "panels")}, **opts}
        if self._styled and self._kept_styles():
            opts["style"] = self._kept_styles()
        if self._styled and self._kept_legend():
            opts["legend"] = self._kept_legend()
        if self._kept_panels():
            opts["panels"] = self._kept_panels()
        self._data.wired = {name for name, ids in inputs.items() if ids}
        problem = node.validate(opts, self._data) if node.validate else None
        if problem:
            self.wizard.set_status(problem)
            return
        step = self._step
        self.wizard.set_status("")
        self.modal.close()
        self._context.submit(node.key, opts, inputs, step.id if step else None)


def _entry_name(label):
    """A step's choice label ("Step 4.1: Lines → Polygon") as the legend names it: the block's title."""
    return re.sub(r"\s+→\s+[^→]+$", "", re.sub(r"^Step\s+[\d.]+:\s*", "", label))


def _shown(default):
    """A field's default as the text of its box: "" for none, 60 not 60.0."""
    if default is None:
        return ""
    if isinstance(default, float) and default == int(default) and abs(default) < 1e15:
        return str(int(default))
    return str(default)


def _fill(select, choices, nth=0, default=None, empty="Nothing to choose"):
    """
    Replace a Select's options with `{value: label}`, keeping the current choice
    if it is still on offer; otherwise `default`, else the `nth` option.
    """
    previous = select.value
    select.clear()
    if not choices:
        select.add(Option(empty, value=""))
        return
    for value, label in choices.items():
        select.add(Option(str(label), value=value))
    keys = list(choices)
    if previous in keys:
        select.value = previous
    elif default is not None and default in keys:
        select.value = default
    else:
        select.value = keys[min(nth, len(keys) - 1)]


def _check_only(group, values):
    """Check exactly `values` in a CheckboxGroup."""
    wanted = set(values or [])
    group.set_all(False)
    for value, box in group._boxes.items():
        box._dom_element.checked = value in wanted
    group._changed()


def _number(value):
    """A float from a number input, or None when blank or invalid."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _positive(value):
    """A positive float from a number input, or None when blank or invalid."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None
