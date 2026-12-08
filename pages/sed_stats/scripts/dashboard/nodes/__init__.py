"""
Every node a workflow can use, and the menu that lists them.

Nodes come in two kinds: compute nodes (`compute`) that turn one type of data
into another, and graphs (`graphs`) that end a chain by drawing it.
"""
from dataclasses import replace

from workflow_lib.types import Points, Polygons

from .base import (
    CHECKBOX, COLOR, Context, DATA_PAGE, DIMENSION, DIMENSIONS, Field, NUMBER, Node,
    OPTIONS_PAGE, SAMPLE, SAMPLES, SELECT, StepOutput, TEXT, context_of, likely_column,
)
from ..plots import styled
from .compute import COMPUTE_NODES
from .graphs import GRAPH_NODES
from .groundwater import GROUNDWATER_NODES
from .hydro import HYDRO_NODES
from .isotope import ISOTOPE_NODES
from .joins import JOIN_NODES
from .isotope_plots import ISOTOPE_PLOT_NODES
from .evaporation import EVAPORATION_NODES
from .lines import LINE_NODES
from .maps import MAP_NODES
from .mixing import MIXING_NODES
from .outlines import table_outlines
from .tablework import TABLE_NODES

NODES = {node.key: node for node in COMPUTE_NODES + [table_outlines] + TABLE_NODES + ISOTOPE_NODES + ISOTOPE_PLOT_NODES + HYDRO_NODES + GROUNDWATER_NODES + EVAPORATION_NODES + LINE_NODES + JOIN_NODES + MIXING_NODES + MAP_NODES + GRAPH_NODES}

# Menu order: the categories a node can name, and what each is for.
CATEGORIES = ("Describe", "Transform", "Compare", "Model", "Groundwater", "Map", "Graph")


def specs():
    """{key: NodeSpec} for the workflow engine."""
    return {key: node.spec for key, node in NODES.items()}


def _tagged(step, batch):
    """
    `batch` (a list, or {output name: list}) with each Points and Polygons marked with the source it
    came from and its step's title, so a graph can treat each input as one item and name it in its legend.
    """
    title = step.title or NODES[step.tool].label

    def mark(items, name):
        source = f"{step.id}.{name}" if name else step.id
        return [replace(item, item=source, item_title=title) if isinstance(item, (Points, Polygons)) else item
                for item in items]
    if isinstance(batch, dict):
        return {name: mark(items, name) for name, items in batch.items()}
    return mark(batch, "")


def compute(step, inputs):
    """The engine's compute callback: run a compute step's node."""
    batch, report = NODES[step.tool].run(inputs, step.options)
    return _tagged(step, batch), report


def render(step, inputs):
    """The engine's render callback: run a graph step's node, drawing in the style set on the graph."""
    from ..graph_style import styles_for
    with styled(styles_for(step, inputs) or None):
        output = NODES[step.tool].run(inputs, step.options)
    _retitle_plots(output, step.options.get("title"))
    return output


def _retitle_plots(output, title):
    """
    A graph block's title is its graphs' title: the one plot is headed by it, and each of several by
    it and what that plot is of ("Elderberries — Rain"). A block with no title keeps the plots' own.
    """
    title = str(title or "").strip()
    if not title:
        return
    charts = getattr(output, "charts", None) or []
    for _, chart in charts:
        own = chart.title_text()
        chart.retitle(title if len(charts) == 1 or not own else f"{title} — {own}")


def menu():
    """{category: [node keys]} in menu order, skipping empty categories."""
    found = {}
    for category in CATEGORIES:
        keys = [n.key for n in NODES.values()
                if n.spec.category == category and getattr(n, "listed", True)]
        if keys:
            found[category] = keys
    return found


__all__ = ["CHECKBOX", "COLOR", "CATEGORIES", "Context", "DATA_PAGE", "DIMENSION",
           "DIMENSIONS", "Field", "NODES", "NUMBER", "Node", "OPTIONS_PAGE",
           "SAMPLE", "SAMPLES", "SELECT", "StepOutput", "TEXT", "compute",
           "context_of", "likely_column", "menu", "render", "specs"]
