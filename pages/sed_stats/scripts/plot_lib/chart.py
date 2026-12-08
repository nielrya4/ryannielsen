"""Plotly-backed chart macro.

Plotly renders cartesian plots as real SVG in the DOM, so vector export is
native rather than a rasterized canvas snapshot.

Uses the `cartesian` bundle rather than `basic`: basic registers only bar, pie
and scatter, and the bivariate density plots need heatmap.
"""
import base64

import js

from antioch.elements import Div
from antioch.macros.js_library import JSLibraryMacro


PNG_SCALE = 4        # a PNG has this many times the pixels across and down that the plot is shown with (about 380 dpi)


# Plotly cannot draw a legend marker as a gradient, so a trace that carries a colour map in its meta
# ("gradient": [colour, ...], coloured by value) has its legend marker painted with a diagonal gradient of
# it after each draw: the marker's own shape, filled from the first colour (lower left) to the last.
_GRADIENT_JS = """
(function (gd) {
  if (!gd || gd.__sedGradients) { return; }
  gd.__sedGradients = true;
  const NS = 'http://www.w3.org/2000/svg';
  function paint() {
    const svg = Array.prototype.find.call(gd.querySelectorAll('svg.main-svg'),
                                          function (s) { return s.querySelector('.legend'); });
    if (!svg) { return; }
    svg.querySelectorAll('linearGradient[data-sed]').forEach(function (g) { g.remove(); });
    let defs = svg.querySelector('defs');
    if (!defs) { defs = document.createElementNS(NS, 'defs'); svg.insertBefore(defs, svg.firstChild); }
    svg.querySelectorAll('.legend g.traces').forEach(function (item, index) {
      const datum = item.__data__;
      const found = datum && (datum[0] || datum);
      const trace = found && found.trace;
      const colours = trace && trace.meta && trace.meta.gradient;
      if (!colours || !colours.length) { return; }
      const id = 'sedgrad-' + gd.id + '-' + index;
      const gradient = document.createElementNS(NS, 'linearGradient');
      gradient.setAttribute('id', id);
      gradient.setAttribute('data-sed', '1');
      gradient.setAttribute('x1', '0'); gradient.setAttribute('y1', '1');
      gradient.setAttribute('x2', '1'); gradient.setAttribute('y2', '0');
      colours.forEach(function (colour, i) {
        const stop = document.createElementNS(NS, 'stop');
        stop.setAttribute('offset', String(colours.length > 1 ? i / (colours.length - 1) : 0));
        stop.setAttribute('stop-color', colour);
        gradient.appendChild(stop);
      });
      defs.appendChild(gradient);
      item.querySelectorAll('.legendpoints path').forEach(function (shape) {
        shape.style.setProperty('fill', 'url(#' + id + ')');
        shape.style.setProperty('fill-opacity', '1');
        shape.style.setProperty('stroke', 'none');
      });
    });
  }
  gd.on('plotly_afterplot', paint);
  paint();
})
"""
_gradient_painter = []


def _paint_legend_gradients(graph_div):
    """Have the plot's legend markers painted with their colour maps now and after every later draw."""
    if not _gradient_painter:
        _gradient_painter.append(js.eval(_GRADIENT_JS))
    _gradient_painter[0](graph_div)


class PlotlyChart(JSLibraryMacro):
    """
    Chart backed by plotly.js.

    Usage:
        chart = PlotlyChart(
            traces=[{"type": "bar", "x": ["a", "b"], "y": [1, 2], "name": "S1"}],
            layout={"title": {"text": "Counts"}},
        )
        DOM.add(chart.element)
        chart.download_svg("counts")
    """

    def __init__(self, traces=None, layout=None, config=None,
                 width=760, height=420, **kwargs):
        """
        Args:
            traces: List of plotly trace dicts
            layout: Plotly layout dict, merged over the defaults
            config: Plotly config dict, merged over the defaults
            width/height: Plot size in pixels
        """
        super().__init__(macro_type="plotly_chart", **kwargs)

        self._set_state(
            traces=traces or [],
            layout=layout or {},
            config=config or {},
            width=width,
            height=height,
        )

        self._init_macro()

    def _get_library_dependencies(self):
        return {
            'scripts': ['antioch/lib/vendor/plotly-cartesian.min.js'],
            'stylesheets': [],
        }

    def _get_library_global_name(self):
        return 'Plotly'

    def _create_elements(self):
        container = self._register_element(
            'container', self._create_container({"width": "100%"})
        )
        holder = self._register_element('holder', Div())
        holder.set_attribute("id", f"plotly_{self._id}")
        container.add(holder)
        return container

    def _build_layout(self):
        layout = {
            'width': self._get_state('width'),
            'height': self._get_state('height'),
            'margin': {'l': 60, 'r': 20, 't': 50, 'b': 50},
            'font': {'size': 12},
            'hovermode': 'closest',
            'showlegend': True,
        }
        layout.update(self._get_state('layout'))
        return layout

    def _build_config(self):
        config = {
            'displaylogo': False,
            'displayModeBar': True,  # always visible; hover-to-reveal is unusable on touch
            'responsive': False,
            # Makes the modebar's camera button emit SVG instead of PNG.
            'toImageButtonOptions': {'format': 'svg', 'filename': 'chart'},
        }
        config.update(self._get_state('config'))
        return config

    def _create_js_instance(self):
        # Plotly's API is keyed on the graph div itself, so that element is the
        # instance. newPlot returns a promise we don't need to await: every
        # later call goes through the same div.
        graph_div = self._get_element('holder')._dom_element
        js.Plotly.newPlot(
            graph_div,
            self._to_js(self._get_state('traces')),
            self._to_js(self._build_layout()),
            self._to_js(self._build_config()),
        )
        _paint_legend_gradients(graph_div)
        return graph_div

    def _cleanup_js_instance(self):
        if self.js_instance:
            js.Plotly.purge(self.js_instance)

    # ========== Public API ==========

    def update(self, traces=None, layout=None):
        """Re-render with new traces/layout via Plotly.react (diffed, not rebuilt)."""
        self.ensure_initialized()
        if traces is not None:
            self._set_state(traces=traces)
        if layout is not None:
            self._set_state(layout=layout)
        js.Plotly.react(
            self.js_instance,
            self._to_js(self._get_state('traces')),
            self._to_js(self._build_layout()),
            self._to_js(self._build_config()),
        )
        _paint_legend_gradients(self.js_instance)
        return self

    async def to_svg(self):
        """The plot's SVG markup, for callers that want to package it up."""
        self.ensure_initialized()
        data_uri = await js.Plotly.toImage(self.js_instance, self._to_js({
            'format': 'svg',
            'width': self._get_state('width'),
            'height': self._get_state('height'),
        }))
        # Plotly returns "data:image/svg+xml,<percent-encoded markup>"
        return js.decodeURIComponent(data_uri.split(",", 1)[1])

    def retitle(self, text):
        """Put `text` at the top of the plot, in place of its title."""
        layout = dict(self._get_state('layout') or {})
        layout["title"] = {**(layout.get("title") or {}), "text": text}
        self._set_state(layout=layout)
        if self.is_initialized:
            js.Plotly.relayout(self.js_instance, self._to_js({"title.text": text}))
        return self

    def title_text(self):
        """The title the plot has now ("" for none)."""
        title = (self._get_state('layout') or {}).get("title")
        return (title.get("text") if isinstance(title, dict) else title) or ""

    async def to_png(self, scale=PNG_SCALE):
        """The plot as PNG bytes, `scale` times as many pixels across and down as it is shown with."""
        self.ensure_initialized()
        data_uri = await js.Plotly.toImage(self.js_instance, self._to_js({
            'format': 'png', 'scale': scale,
            'width': self._get_state('width'), 'height': self._get_state('height'),
        }))
        return base64.b64decode(str(data_uri).split(",", 1)[1])

    def download_png(self, filename="chart", scale=PNG_SCALE):
        """Trigger a browser download of the plot as a high-resolution PNG."""
        self.ensure_initialized()
        js.Plotly.downloadImage(self.js_instance, self._to_js({
            'format': 'png', 'scale': scale, 'filename': filename,
            'width': self._get_state('width'), 'height': self._get_state('height'),
        }))
        return self

    def download_svg(self, filename="chart"):
        """Trigger a browser download of the plot as SVG."""
        self.ensure_initialized()
        js.Plotly.downloadImage(self.js_instance, self._to_js({
            'format': 'svg',
            'filename': filename,
            'width': self._get_state('width'),
            'height': self._get_state('height'),
        }))
        return self

    def resize(self):
        """Re-fit the plot to its container, after becoming visible again."""
        if self.is_initialized:
            js.Plotly.Plots.resize(self.js_instance)
        return self

    @property
    def is_ready(self):
        return self.is_initialized
