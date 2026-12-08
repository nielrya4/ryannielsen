"""Chart construction shared by the builders.

`charts` is always the running list of (name, PlotlyChart) pairs for the output
being built; the output window uses it for resizing and for the SVG/zip export, so
every plot has to be registered there as it is made.
"""
from contextlib import contextmanager

from plot_lib import PlotlyChart, apply_style

from .config import CHART_WIDTH


_ACTIVE_STYLE = [None]


@contextmanager
def styled(style):
    """Draw every plot made inside the block in `style` (a workflow_lib Style, a list of them, or None for as drawn)."""
    before = _ACTIVE_STYLE[0]
    _ACTIVE_STYLE[0] = style
    try:
        yield
    finally:
        _ACTIVE_STYLE[0] = before


def make_plot(charts, traces, title, x_title, y_title, height=420,
              show_legend=True, filename=None, extra_layout=None, series=None, ranges=None):
    """
    Build a plot and register it under `filename` for export.

    `series` and `ranges` matter to a plot that is one panel of several: they say what the whole graph
    holds (every series, the range of each value) so a Style colours every panel alike.
    """
    name = filename or title.replace(" ", "_")
    layout = {
        "title": {"text": title},
        "xaxis": {"title": {"text": x_title}},
        "yaxis": {"title": {"text": y_title}, "rangemode": "tozero"},
        "showlegend": show_legend,
        "legend": {"orientation": "v", "x": 1.02, "y": 1},
        "barmode": "group",
    }
    if extra_layout:
        layout.update(extra_layout)
    traces, layout = apply_style(traces, layout, _ACTIVE_STYLE[0], x_title, y_title, series, ranges)

    chart = PlotlyChart(
        traces=traces,
        layout=layout,
        config={"toImageButtonOptions": {"format": "svg", "filename": name}},
        width=CHART_WIDTH,
        height=height,
    )
    charts.append((name, chart))
    return chart
