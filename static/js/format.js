/**
 * Pure formatting and layout helpers for the plan view. No DOM access, so they are unit-tested in Node.
 */

import { label } from "./i18n.js";

export const NAQI_MAX = 500;

/** Impact metrics in the order they are most meaningful to a family. */
export const METRIC_PRIORITY = [
  "pm25_inhaled",
  "indoor_pm25",
  "cigarettes_avoided",
  "kitchen_pm25",
  "in_car_pm25",
  "co2_saved",
  "o3_exposure",
  "no2_exposure",
  "pm25_ug_avoided",
];
const MAX_HIGHLIGHTS = 6;

/** "HH:MM" from a naive local ISO timestamp such as "2026-11-29T15:00:00". */
export function clock(iso) {
  return String(iso).slice(11, 16);
}

/** "15:00–17:00" for a time window, or null. */
export function timeRange(window) {
  return window ? `${clock(window.start)}–${clock(window.end)}` : null;
}

/** True when `iso` falls on a later calendar day than `firstIso` (both local ISO timestamps). */
export function isLaterDay(iso, firstIso) {
  return String(iso).slice(0, 10) > String(firstIso).slice(0, 10);
}

/** Position of an AQI value on the 0–500 scale, as a percentage clamped to [0, 100]. */
export function scalePercent(naqi) {
  return Math.min(100, Math.max(0, (Number(naqi) / NAQI_MAX) * 100));
}

/** SVG stroke-dasharray that fills a ring of radius `radius` in proportion to the AQI. */
export function gaugeDash(naqi, radius = 80) {
  const circumference = 2 * Math.PI * radius;
  const length = (scalePercent(naqi) / 100) * circumference;
  return `${length.toFixed(1)} ${circumference.toFixed(1)}`;
}

/** Format a number for display: integers stay whole, others get one decimal. */
export function formatNumber(value) {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

/** Display parts of an impact: { value: "80%", unit: "", label: "…" } localised by metric. */
export function formatImpact(impact, lang) {
  const isPercent = impact.unit === "%";
  const metricLabel = label(lang, "metric", impact.metric);
  return {
    value: isPercent ? `${formatNumber(impact.value)}%` : formatNumber(impact.value),
    unit: isPercent ? "" : label(lang, "unit", impact.unit),
    label: metricLabel === impact.metric ? impact.label : metricLabel,
  };
}

/** All plan items across sections. */
export function allItems(plan) {
  return [...(plan.routine ?? []), ...(plan.indoor ?? []), ...(plan.swaps ?? []), ...(plan.community ?? [])];
}

/** The best (largest) value for each priority metric, with the item that achieves it. */
export function impactHighlights(plan) {
  const best = new Map();
  for (const item of allItems(plan)) {
    for (const impact of item.impacts ?? []) {
      if (!METRIC_PRIORITY.includes(impact.metric)) continue;
      const current = best.get(impact.metric);
      if (!current || impact.value > current.impact.value) best.set(impact.metric, { impact, title: item.title });
    }
  }
  return METRIC_PRIORITY.filter((metric) => best.has(metric))
    .map((metric) => best.get(metric))
    .slice(0, MAX_HIGHLIGHTS);
}

/**
 * Geometry for the forecast bar chart.
 * Returns bars ({x, y, width, height, naqi, category, hour}) and the x-span of the best window, if any.
 */
export function forecastLayout(points, window, { width = 720, height = 160, gap = 4, axis = 22 } = {}) {
  const count = Math.max(points.length, 1);
  const slot = width / count;
  const plotHeight = height - axis;
  const bars = points.map((point, index) => {
    const barHeight = Math.max(2, (Math.min(point.naqi, NAQI_MAX) / NAQI_MAX) * plotHeight);
    return {
      x: index * slot + gap / 2,
      y: plotHeight - barHeight,
      width: Math.max(1, slot - gap),
      height: barHeight,
      naqi: point.naqi,
      category: point.category,
      hour: clock(point.time),
    };
  });
  const midnightIndex = points.findIndex((point, index) => index > 0 && clock(point.time) === "00:00");
  const midnight = midnightIndex > 0 ? midnightIndex * slot : null;
  let best = null;
  if (window) {
    const start = points.findIndex((p) => p.time === window.start);
    if (start >= 0) {
      const end = points.findIndex((p) => p.time >= window.end);
      const last = end === -1 ? points.length : end;
      best = { x: start * slot, width: (last - start) * slot };
    }
  }
  return { bars, best, midnight, plotHeight, slot };
}

/** Text for the AQI card's meta line inputs. */
export function pollutantName(lang, pollutant) {
  return label(lang, "pollutant", pollutant);
}
