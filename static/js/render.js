/**
 * Renders a plan response into the results section. Text only via textContent (see dom.js).
 */

import { $, el, fill, showMessage } from "./dom.js";
import { renderForecast } from "./forecast.js";
import {
  formatImpact,
  gaugeDash,
  impactHighlights,
  isLaterDay,
  pollutantName,
  scalePercent,
  timeRange,
} from "./format.js";
import { label, t } from "./i18n.js";

function impactList(impacts, lang) {
  const list = el("ul", "impacts");
  for (const impact of impacts) {
    const parts = formatImpact(impact, lang);
    const entry = el("li", "impact");
    entry.append(el("span", "impact-value", `${parts.value}${parts.unit ? ` ${parts.unit}` : ""}`));
    entry.append(el("span", "impact-label", parts.label));
    list.append(entry);
  }
  return list;
}

/** AI-written text is in the plan's language, which can differ from the interface language. */
function renderItems(listId, items, lang, textLang) {
  if (!items.length) {
    fill($(listId), [el("li", "empty", t(lang, "empty"))]);
    return;
  }
  fill(
    $(listId),
    items.map((item) => {
      const row = el("li", "item");
      const body = el("div", "item-body");
      body.lang = textLang;
      body.append(el("h4", "item-title", item.title), el("p", "item-why", item.why));
      if (item.time_slot) body.append(el("span", "item-slot", item.time_slot));
      row.append(body, impactList(item.impacts, lang));
      return row;
    }),
  );
}

function renderHighlights(plan, lang) {
  const highlights = impactHighlights(plan);
  if (!highlights.length) {
    fill($("highlights"), [el("li", "empty", t(lang, "noHighlights"))]);
    return;
  }
  fill(
    $("highlights"),
    highlights.map(({ impact, title }) => {
      const parts = formatImpact(impact, lang);
      const card = el("li", "highlight");
      const value = el("p", "highlight-value", parts.value);
      if (parts.unit) value.append(el("span", "highlight-unit", parts.unit));
      card.append(value, el("p", "highlight-label", parts.label), el("p", "highlight-source", t(lang, "from", { title })));
      return card;
    }),
  );
}

function renderAqi(plan, lang) {
  const { aqi, situation } = plan;
  const place = plan.location.name || t(lang, "yourArea");
  $("aqi-heading").textContent = t(lang, "aqiKicker", { place });
  $("aqi-number").textContent = String(aqi.naqi);
  $("aqi-category").textContent = label(lang, "category", aqi.category);
  $("aqi-meta").textContent = t(lang, "aqiMeta", {
    pollutant: pollutantName(lang, aqi.dominant),
    us: aqi.us_aqi ?? "—",
  });
  $("aqi-marker").style.left = `${scalePercent(aqi.naqi)}%`;
  $("aqi-arc").style.strokeDasharray = gaugeDash(aqi.naqi);
  showMessage($("inversion"), situation.inversion ? t(lang, "inversion", { hours: situation.inversion_hours }) : "");
  document.body.dataset.band = aqi.category;
}

function renderContext(plan, lang) {
  $("summary").textContent = plan.summary;
  $("summary").lang = plan.language;
  fill(
    $("sources"),
    plan.situation.sources.map((source) => el("li", "chip", label(lang, "source", source))),
  );
  fill(
    $("risks"),
    plan.risks.map((risk) => {
      const chip = el("li", "risk");
      chip.dataset.tier = risk.tier;
      chip.append(
        el("span", "risk-dot", t(lang, "members", { count: risk.count })),
        el("span", null, label(lang, "group", risk.group)),
        el("span", "risk-tier", `· ${label(lang, "tier", risk.tier)}`),
      );
      return chip;
    }),
  );
  const outdoor = dayRange(plan, plan.best_outdoor, lang);
  const airing = dayRange(plan, plan.airing, lang);
  fill($("windows"), [
    el("li", "window", outdoor ? t(lang, "bestOutdoor", { range: outdoor }) : t(lang, "noOutdoor")),
    el("li", "window", airing ? t(lang, "airing", { range: airing }) : t(lang, "noAiring")),
  ]);
}

/** "15:00–17:00", prefixed with "Tomorrow" when the window falls after midnight. */
function dayRange(plan, window, lang) {
  const range = timeRange(window);
  if (!range || !plan.forecast.length) return range;
  return isLaterDay(window.start, plan.forecast[0].time) ? `${t(lang, "tomorrow")} ${range}` : range;
}

function modeNote(plan, lang) {
  if (plan.is_demo) return t(lang, "demoNote");
  if (plan.is_mock) return t(lang, "mockNote");
  return "";
}

/** Fill every part of the results section for `plan`, in UI language `lang`. */
export function renderPlan(plan, lang) {
  renderAqi(plan, lang);
  renderContext(plan, lang);
  renderForecast(plan, lang);
  for (const [listId, items] of [
    ["list-routine", plan.routine],
    ["list-indoor", plan.indoor],
    ["list-swaps", plan.swaps],
    ["list-community", plan.community ?? []],
  ]) {
    renderItems(listId, items, lang, plan.language);
  }
  renderHighlights(plan, lang);
  showMessage($("mode-note"), modeNote(plan, lang));
  showMessage($("urgent-note"), plan.urgent_note);
  $("disclaimer").textContent = plan.disclaimer;
}
