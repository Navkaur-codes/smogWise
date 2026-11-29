/**
 * The 24-hour forecast: an inline SVG bar chart (with title/desc) plus an equivalent data table.
 */

import { $, el, fill, svg } from "./dom.js";
import { forecastLayout } from "./format.js";
import { label, t } from "./i18n.js";

const WIDTH = 720;
const HEIGHT = 170;
const LABEL_EVERY = 3;

/** Draw the chart and table for `plan.forecast`, highlighting the best outdoor window. */
export function renderForecast(plan, lang) {
  const { bars, best, plotHeight } = forecastLayout(plan.forecast, plan.best_outdoor, { width: WIDTH, height: HEIGHT });
  const chart = svg("svg", {
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    role: "img",
    "aria-labelledby": "chart-title chart-desc",
  });
  chart.append(svg("title", { id: "chart-title" }, t(lang, "chartTitle")));
  chart.append(svg("desc", { id: "chart-desc" }, t(lang, "chartDesc")));

  if (best) {
    chart.append(svg("rect", { class: "best-band", x: best.x, y: 0, width: best.width, height: plotHeight, rx: 6 }));
    chart.append(svg("text", { class: "best-label", x: best.x + 6, y: 14 }, t(lang, "bestShort")));
  }
  bars.forEach((bar, index) => {
    chart.append(
      svg("rect", {
        class: `bar bar-${bar.category}`,
        x: bar.x,
        y: bar.y,
        width: bar.width,
        height: bar.height,
        rx: 3,
      }),
    );
    if (index % LABEL_EVERY === 0) {
      chart.append(svg("text", { class: "axis-label", x: bar.x, y: HEIGHT - 4 }, bar.hour));
    }
  });
  fill($("forecast-chart"), [chart]);

  fill(
    $("forecast-rows"),
    bars.map((bar) => {
      const row = el("tr");
      row.append(el("td", null, bar.hour), el("td", null, String(bar.naqi)), el("td", null, label(lang, "category", bar.category)));
      return row;
    }),
  );
}
