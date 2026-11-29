import assert from "node:assert/strict";
import { test } from "node:test";

import {
  clock,
  forecastLayout,
  formatImpact,
  formatNumber,
  gaugeDash,
  impactHighlights,
  isLaterDay,
  scalePercent,
  timeRange,
} from "../../static/js/format.js";

const hourly = (hours, naqi = 200) =>
  hours.map((h) => ({ time: `2026-11-29T${String(h).padStart(2, "0")}:00:00`, naqi, category: "poor" }));

test("clock and timeRange read local ISO times", () => {
  assert.equal(clock("2026-11-29T15:00:00"), "15:00");
  assert.equal(timeRange({ start: "2026-11-29T15:00:00", end: "2026-11-29T17:00:00" }), "15:00–17:00");
  assert.equal(timeRange(null), null);
});

test("scalePercent clamps to the 0–500 scale", () => {
  assert.equal(scalePercent(250), 50);
  assert.equal(scalePercent(900), 100);
  assert.equal(scalePercent(-5), 0);
});

test("formatNumber keeps integers whole and rounds others to one decimal", () => {
  assert.equal(formatNumber(80), "80");
  assert.equal(formatNumber(1.25), "1.3");
});

test("formatImpact localises by metric and unit", () => {
  const percent = formatImpact({ metric: "pm25_inhaled", value: 80, unit: "%", label: "x" }, "en");
  assert.deepEqual(percent, { value: "80%", unit: "", label: "less PM2.5 breathed in" });
  const hindi = formatImpact({ metric: "co2_saved", value: 12.5, unit: "kg CO₂/week", label: "x" }, "hi");
  assert.equal(hindi.unit, "किग्रा CO₂/सप्ताह");
  const unknown = formatImpact({ metric: "new_metric", value: 3, unit: "AQI", label: "server label" }, "en");
  assert.equal(unknown.label, "server label");
});

test("impactHighlights keeps the best value per metric in priority order", () => {
  const plan = {
    routine: [{ title: "Mask", impacts: [{ metric: "pm25_inhaled", value: 80, unit: "%" }] }],
    indoor: [
      { title: "Purifier", impacts: [{ metric: "indoor_pm25", value: 90, unit: "%" }] },
      { title: "Windows", impacts: [{ metric: "indoor_pm25", value: 33, unit: "%" }, { metric: "window_naqi", value: 160 }] },
    ],
    swaps: [{ title: "Metro", impacts: [{ metric: "co2_saved", value: 12, unit: "kg CO₂/week" }] }],
  };
  const highlights = impactHighlights(plan);
  assert.deepEqual(
    highlights.map((h) => [h.impact.metric, h.title]),
    [
      ["pm25_inhaled", "Mask"],
      ["indoor_pm25", "Purifier"],
      ["co2_saved", "Metro"],
    ],
  );
  assert.deepEqual(impactHighlights({}), []);
});

test("forecastLayout scales bars and spans the best window", () => {
  const points = hourly([14, 15, 16, 17]);
  points[1].naqi = 500;
  const window = { start: "2026-11-29T15:00:00", end: "2026-11-29T17:00:00", mean_naqi: 180 };
  const { bars, best, plotHeight, slot } = forecastLayout(points, window, { width: 400, height: 122, gap: 0, axis: 22 });
  assert.equal(slot, 100);
  assert.equal(bars[1].height, plotHeight);
  assert.equal(bars[0].height, plotHeight * 0.4);
  assert.equal(bars[0].hour, "14:00");
  assert.deepEqual(best, { x: 100, width: 200 });
});

test("forecastLayout handles a window running to the end, a missing window and no points", () => {
  const points = hourly([14, 15]);
  const tail = forecastLayout(points, { start: points[1].time, end: "2026-11-29T16:00:00" }, { width: 200, gap: 0 });
  assert.deepEqual(tail.best, { x: 100, width: 100 });
  assert.equal(forecastLayout(points, { start: "2026-11-30T09:00:00", end: "x" }).best, null);
  assert.equal(forecastLayout(points, null).best, null);
  assert.deepEqual(forecastLayout([], null).bars, []);
});

test("gaugeDash fills the ring in proportion to the AQI", () => {
  assert.equal(gaugeDash(250, 10), "31.4 62.8");
  assert.equal(gaugeDash(0, 10), "0.0 62.8");
  assert.equal(gaugeDash(999), "502.7 502.7");
});

test("isLaterDay compares calendar days of local timestamps", () => {
  assert.equal(isLaterDay("2026-11-30T15:00:00", "2026-11-29T22:00:00"), true);
  assert.equal(isLaterDay("2026-11-29T23:00:00", "2026-11-29T22:00:00"), false);
});

test("forecastLayout marks midnight, but not when the strip starts at midnight", () => {
  const evening = hourly([22, 23, 0, 1]).map((p, i) => (i >= 2 ? { ...p, time: p.time.replace("11-29", "11-30") } : p));
  assert.equal(forecastLayout(evening, null, { width: 400, gap: 0 }).midnight, 200);
  assert.equal(forecastLayout(hourly([0, 1]), null).midnight, null);
  assert.equal(forecastLayout(hourly([14, 15]), null).midnight, null);
});
