"""The Mixture model tool's output: unmixing a sink sample into its sources."""
import math

import numpy as np

from antioch.elements import Div, P

from plot_lib import bars_with_errors_trace, categorical_color, line_trace
from sed_stats import mixture
from workflow_lib import NodeProblem
from workflow_lib.types import Proportions

from .config import MIXTURE_METRICS
from .plots import make_plot
from .tables import result_table

CAPTION_STYLE = {"font-size": "13px", "color": "#555", "margin": "0 0 6px 0"}

TRIAL_COLOR = "rgba(0, 191, 214, 0.55)"
SINK_COLOR = "#1f4fd8"
CONTRIBUTION_COLOR = "#8e5b42"


def _model(series, opts, dimension):
    """
    Fit the sink as a mixture of the other samples in `series`.

    Returns:
        (MixtureResult, the sink's values)

    Raises:
        NodeProblem: if the sink is missing or there are too few sources
    """
    sink_name = opts["sink"]
    sink = next((data for name, data in series if name == sink_name), None)
    sources = [(name, data) for name, data in series if name != sink_name]
    if sink is None:
        raise NodeProblem(f"The sink sample '{sink_name}' has no data for "
                          f"'{dimension}'.")
    if len(sources) < 2:
        raise NodeProblem("Need at least two source samples with data to unmix.")
    result = mixture.monte_carlo_model(
        sink_values=sink,
        source_values=[data for _, data in sources],
        source_names=[name for name, _ in sources],
        n_trials=opts["trials"],
        metric=opts["metric"],
        refine=opts.get("refine", True),
    )
    return result, sink


def unmix_lines(lines, opts):
    """
    A sink's mix of the other samples' curves, as Proportions.

    The Proportions carry what a graph needs to show the fit as well — the
    best trial curves and the sink they chase — under `meta`.
    """
    result, sink = _model(lines.series(mixture.expected_form(opts["metric"])),
                          opts, lines.name)
    return _proportions(
        lines.name, opts, result,
        _summary_text(opts["sink"], opts["metric"], opts["trials"], result),
        {"labels": lines.x, "sink": sink})


def unmix_raster(raster, opts):
    """The same for bivariate densities."""
    density_set = raster.density_set
    sink_name = opts["sink"]
    sink = dict(density_set.entries).get(sink_name)
    sources = [(name, grid) for name, grid in density_set.entries
               if name != sink_name]
    if sink is None:
        raise NodeProblem(f"The sink sample '{sink_name}' has no paired values "
                          f"for {raster.name}.")
    if len(sources) < 2:
        raise NodeProblem("Need at least two source samples to unmix.")
    result = mixture.monte_carlo_model_2d(
        sink=sink, sources=[grid for _, grid in sources],
        source_names=[name for name, _ in sources],
        n_trials=opts["trials"], metric=opts["metric"],
        refine=opts.get("refine", True))
    info = MIXTURE_METRICS[opts["metric"]]
    note = (f"{opts['trials']:,} trials against {sink_name} over {raster.name}, "
            f"scored by 2D {info['label']} ({info['note']}). {_fit(result)} "
            f"{density_set.method_note.capitalize()}, "
            f"{len(density_set.x_values)}×{len(density_set.y_values)} grid.")
    warning = density_set.order_warning(opts["metric"])
    return _proportions(raster.name, opts, result,
                        f"{note} {warning}" if warning else note,
                        {"surfaces": (raster, sink)})


def _proportions(name, opts, result, note, meta):
    return Proportions(
        name=name,
        names=[c.name for c in result.contributions],
        values=[c.contribution for c in result.contributions],
        errors=[c.standard_deviation for c in result.contributions],
        label=(f"% contribution ({estimate_label(result)}, "
               f"{MIXTURE_METRICS[opts['metric']]['label']})"),
        note=note,
        meta={**meta, "result": result, "metric": opts["metric"],
              "sink_name": opts["sink"], "spread_n": len(result.top_scores)})


def draw_proportions(charts, proportions, show_fit=False):
    """Bars with error bars, a table, and (1D) optionally the fit behind them."""
    wrapper = Div(P(proportions.note, style=CAPTION_STYLE))
    meta = proportions.meta
    if show_fit and "labels" in meta:
        wrapper.add(_top_trials_plot(
            charts, meta["labels"], meta["sink"], meta["sink_name"],
            proportions.name, meta["result"]))
    elif show_fit and "surfaces" in meta:
        # Imported here: the bivariate module itself imports this one.
        from .bivariate_mixture import _surfaces
        raster, sink = meta["surfaces"]
        wrapper.add(_surfaces(charts, raster.name, meta["sink_name"],
                              raster.density_set, sink, meta["result"],
                              raster.x_name, raster.y_name))
    wrapper.add(
        contribution_bar(charts, f"{proportions.name} — relative contribution",
                         proportions.names, proportions.values, proportions.errors,
                         f"{proportions.name}_mixture_contribution"),
        _detail_table(meta["detail"]) if "detail" in meta else
        _table(proportions.label, proportions.names, proportions.values,
               proportions.errors, meta.get("spread_n", 0)))
    return wrapper


BAR_LAYOUTS = {
    "each": "A chart for each result",
    "stacked": "One chart: a stacked bar for each result, the end members its colours",
    "grouped": "One chart: a cluster for each end member, a bar for each result in it",
}


BAR_GROUPS = {
    "result": "Each result",
    "group": "Each group of results: the average of the results of one input",
}


def _labelled(items):
    """[(label, Proportions)]: a result's own label (or its name), made different where two are alike."""
    labels = [str(p.meta.get("label") or p.name) for p in items]
    return [(f"{label} ({labels[:i].count(label) + 1})" if labels.count(label) > 1 else label, p)
            for i, (label, p) in enumerate(zip(labels, items))]


def _combined(labelled):
    """
    One result for each group of results: [(label, Proportions)] with every group's results averaged.

    A result's group is `meta["group"]` (a result with none is a group of its own). A share is the mean
    over the group's results; its error bar is the spread between them and each result's own
    uncertainty added in quadrature, so a group of results that disagree, or that are each uncertain,
    shows it. The label says how many results it is the mean of.
    """
    groups = {}
    for label, p in labelled:
        groups.setdefault(str(p.meta.get("group") or label), []).append(p)
    out = []
    for group, members in groups.items():
        names = list(dict.fromkeys(n for p in members for n in p.names))
        values, errors = [], []
        for n in names:
            held = [(dict(zip(p.names, p.values))[n], dict(zip(p.names, p.errors))[n]) for p in members if n in p.names]
            v = np.array([a for a, _ in held], dtype=float)
            e = np.array([b for _, b in held], dtype=float)
            e = e[~np.isnan(e)]
            between = float(v.std(ddof=1)) if len(v) > 1 else 0.0
            within = float(np.sqrt(np.mean(e ** 2))) if len(e) else 0.0
            values.append(float(v.mean()))
            errors.append(float(np.hypot(between, within)) if (len(e) or len(v) > 1) else float("nan"))
        note = (f"{len(members)} results of {group} are averaged: a bar is their mean, its error bar the "
                "spread between them and each one's own uncertainty added in quadrature."
                if len(members) > 1 else members[0].note)
        out.append((f"{group} (n={len(members)})" if len(members) > 1 else group,
                    Proportions(name=group, names=names, values=values, errors=errors, note=note,
                                label=members[0].label)))
    return out


def draw_contributions(charts, items, layout, title="Relative contribution", combine=False):
    """
    Several results on one chart.

    Args:
        items: [Proportions, ...] each a mixture's shares of the same kind of end members (names
            may differ: a result without an end member leaves its bar out)
        layout: "grouped" (a cluster of bars for each end member, a bar for each result in it) or
            "stacked" (a bar for each result, stacked from its end members; the whole is 100%)
    """
    labelled = _labelled(items)
    if combine:
        labelled = _combined(labelled)
    names = list(dict.fromkeys(n for _, p in labelled for n in p.names))

    def of(proportions, attribute, name):
        found = dict(zip(proportions.names, getattr(proportions, attribute)))
        return found.get(name)

    if layout == "stacked":
        traces = [bars_with_errors_trace([label for label, _ in labelled],
                                         [of(p, "values", n) or 0.0 for _, p in labelled],
                                         [None] * len(labelled), n, categorical_color(i))
                  for i, n in enumerate(names)]
        for trace, n in zip(traces, names):
            trace["customdata"] = [of(p, "errors", n) for _, p in labelled]
            trace["hovertemplate"] = "%{x}<br>%{fullData.name}: %{y:.1f} ± %{customdata:.1f}<extra></extra>"
        x_title, mode = ("Group" if combine else "Result"), "stack"
    else:
        traces = [bars_with_errors_trace(names, [of(p, "values", n) for n in names],
                                         [of(p, "errors", n) for n in names], label, categorical_color(i))
                  for i, (label, p) in enumerate(labelled)]
        x_title, mode = "End member", "group"
    legend = [dict(item, showlegend=True) for item in traces]
    plot = make_plot(
        charts, legend, title, x_title, "% contribution", height=520, show_legend=len(traces) > 1,
        filename="contributions_" + layout,
        extra_layout={
            "barmode": mode,
            "xaxis": {"title": {"text": x_title}, "type": "category", "tickangle": -45},
            "yaxis": {"title": {"text": "% contribution"}, "rangemode": "tozero"},
            "margin": {"l": 60, "r": 20, "t": 50, "b": 170},
        })
    notes = list(dict.fromkeys(p.note for _, p in labelled if p.note))
    rows = [[label, *[_cell(of(p, "values", n), of(p, "errors", n)) for n in names]] for label, p in labelled]
    return Div(*[P(text, style=CAPTION_STYLE) for text in notes], plot.element,
               Div(P("Relative contribution", style={**CAPTION_STYLE, "margin": "16px 0 6px 0"}),
                   result_table(["Result", *names], rows)))


def _cell(value, error):
    if value is None or value != value:
        return "–"
    return f"{value:.1f}" if error is None or error != error else f"{value:.1f} ± {error:.1f}"


def _fit(result):
    if result.refined:
        return f"Optimised best fit: {result.best_score:.4g}."
    return (f"Best of the top {len(result.top_scores)}: {result.best_score:.4g}; "
            f"contributions are their mean.")


def _summary_text(sink_name, metric, trials, result):
    info = MIXTURE_METRICS[metric]
    return (f"{trials:,} trials against {sink_name}, scored by {info['label']} "
            f"({info['note']}). {_fit(result)}")


def _top_trials_plot(charts, labels, sink, sink_name, dimension, result):
    """The best model curves behind the sink they are trying to reproduce."""
    traces = []
    for i, line in enumerate(result.top_lines):
        traces.append(line_trace(
            labels, [float(v) for v in line],
            ("Best fit and top trials" if result.refined else "Top trials")
            if i == 0 else f"Trial {i + 1}",
            color=TRIAL_COLOR, markers=False,
        ))
        # One legend entry stands for the whole bundle.
        traces[-1]["showlegend"] = i == 0
        traces[-1]["hoverinfo"] = "skip"

    # Added last so the sink draws on top of the bundle.
    traces.append(line_trace(labels, sink, sink_name, color=SINK_COLOR, markers=False))
    traces[-1]["line"]["width"] = 3

    y_title = "Probability"
    return Div(make_plot(charts, traces, f"{dimension} — top trials",
                         dimension, y_title,
                         filename=f"{dimension}_mixture_trials").element)


def contribution_bar(charts, title, names, values, errors, filename):
    trace = bars_with_errors_trace(names, values, errors, "Contribution", color=CONTRIBUTION_COLOR)
    return Div(make_plot(
        charts, [trace], title, "Source sample", "% contribution",
        height=460, show_legend=False, filename=filename,
        extra_layout={
            "xaxis": {"title": {"text": "Source sample"},
                      "type": "category", "tickangle": -45},
            # Rotated sample names need room; the default 50px clipped them.
            "margin": {"l": 60, "r": 20, "t": 50, "b": 150},
        },
    ).element)


def _detail_table(detail):
    """A model's own table, when it has more to say than a value and a spread."""
    titles, rows = detail
    return Div(P("Relative contribution", style={**CAPTION_STYLE, "margin": "16px 0 6px 0"}),
               result_table(titles, rows))


def _table(value_title, names, values, errors, spread_n):
    body = [[name,
             "n/a" if math.isnan(value) else f"{value:.2f}",
             "n/a" if math.isnan(error) else f"{error:.2f}"]
            for name, value, error in zip(names, values, errors)]
    return Div(
        P("Relative contribution", style={**CAPTION_STYLE, "margin": "16px 0 6px 0"}),
        result_table(["Source", value_title,
                      f"Std. dev. of best {spread_n} trials"], body),
    )


def estimate_label(result):
    """What the contribution column holds: the optimised fit or a trial mean."""
    return "best fit" if result.refined else f"mean of best {len(result.top_scores)} trials"
