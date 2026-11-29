/**
 * Page controller: language, place search, geolocation, form submission and results.
 */

import { createPlan, fetchConfig, fetchSamplePlan, fetchWeather, searchPlaces } from "./api.js";
import { $, el, fill, showMessage } from "./dom.js";
import { label, pickLanguage, t } from "./i18n.js";
import { parseLink } from "./links.js";
import { buildPlanRequest, placeName } from "./profile.js";
import { renderPlan } from "./render.js";
import { selectTab, setupTabs } from "./tabs.js";

const LANG_KEY = "smogwise-lang";
const DEFAULTS = { commute_mode: "bus_metro", exercise: "morning", cooking_fuel: "lpg_png", heating: "none" };
const GEO_OPTIONS = { enableHighAccuracy: false, timeout: 10_000, maximumAge: 600_000 };

const state = { lang: "en", location: null, plan: null, config: null };

function savedLanguage() {
  try {
    return localStorage.getItem(LANG_KEY);
  } catch {
    return null;
  }
}

function saveLanguage(lang) {
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch {
    /* storage unavailable (private mode): the choice simply is not remembered */
  }
}

function fillOptions() {
  for (const select of document.querySelectorAll("select[data-options]")) {
    const group = select.dataset.options;
    const current = select.value || DEFAULTS[group];
    const values = state.config?.options[group] ?? [];
    fill(
      select,
      values.map((value) => {
        const option = el("option", null, label(state.lang, group, value));
        option.value = value;
        return option;
      }),
    );
    if (values.includes(current)) select.value = current;
  }
}

function applyLanguage(lang) {
  state.lang = pickLanguage(lang);
  document.documentElement.lang = state.lang;
  for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(state.lang, node.dataset.i18n);
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
    node.placeholder = t(state.lang, node.dataset.i18nPlaceholder);
  }
  for (const button of document.querySelectorAll(".lang-btn")) {
    button.setAttribute("aria-pressed", String(button.dataset.lang === state.lang));
  }
  fillOptions();
  showChosenPlace();
  if (state.plan) renderPlan(state.plan, state.lang);
}

function showChosenPlace() {
  const node = $("chosen-place");
  node.textContent = state.location ? t(state.lang, "chosen", { name: state.location.name }) : "";
}

function choosePlace(location, button) {
  state.location = location;
  for (const option of document.querySelectorAll(".place-option")) {
    option.setAttribute("aria-pressed", String(option === button));
  }
  showChosenPlace();
  showMessage($("form-error"), "");
}

async function onSearch(event) {
  event.preventDefault();
  const query = $("city").value.trim();
  const status = $("place-status");
  if (query.length < (state.config?.geocode_min_chars ?? 2)) {
    status.textContent = t(state.lang, "queryShort");
    return;
  }
  status.textContent = t(state.lang, "searching");
  try {
    const results = await searchPlaces(query);
    status.textContent = results.length ? t(state.lang, "placesFound", { count: results.length }) : t(state.lang, "noPlaces");
    fill(
      $("place-results"),
      results.map((result) => {
        const item = el("li");
        const button = el("button", "place-option", placeName(result));
        button.type = "button";
        button.setAttribute("aria-pressed", "false");
        const location = { latitude: result.latitude, longitude: result.longitude, name: placeName(result) };
        button.addEventListener("click", () => choosePlace(location, button));
        item.append(button);
        return item;
      }),
    );
    if (results.length === 1) choosePlace({ ...results[0], name: placeName(results[0]) }, $("place-results").querySelector("button"));
  } catch (error) {
    status.textContent = error.message;
  }
}

function onLocate() {
  const status = $("place-status");
  if (!("geolocation" in navigator)) {
    status.textContent = t(state.lang, "locateDenied");
    return;
  }
  status.textContent = t(state.lang, "locating");
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      fill($("place-results"), []);
      status.textContent = "";
      choosePlace({ latitude: coords.latitude, longitude: coords.longitude, name: t(state.lang, "myLocation") }, null);
    },
    () => {
      status.textContent = t(state.lang, "locateDenied");
    },
    GEO_OPTIONS,
  );
}

function formValues(form) {
  const values = Object.fromEntries(new FormData(form));
  for (const input of form.querySelectorAll('input[type="checkbox"]')) values[input.name] = input.checked;
  return values;
}

function setBusy(busy) {
  $("loading").hidden = !busy;
  $("plan-btn").disabled = busy;
  $("sample-btn").disabled = busy;
  $("main").setAttribute("aria-busy", String(busy));
}

async function showPlan(load) {
  showMessage($("form-error"), "");
  setBusy(true);
  try {
    state.plan = await load();
    renderPlan(state.plan, state.lang);
    $("results").hidden = false;
    selectTab($("tab-routine"), false);
    $("results-title").focus();
  } catch (error) {
    showMessage($("form-error"), error.message);
  } finally {
    setBusy(false);
  }
}

function onPlan(event) {
  event.preventDefault();
  if (!state.location) {
    showMessage($("form-error"), t(state.lang, "needPlace"));
    $("city").focus();
    return;
  }
  const body = buildPlanRequest(formValues(event.currentTarget), state.location, state.lang);
  showPlan(async () => createPlan({ ...body, weather: await fetchWeather(state.location) }));
}

/** +/− buttons beside household counts (pointer convenience; the inputs themselves are keyboard-operable). */
function onStep(event) {
  const button = event.target.closest(".step-btn");
  if (!button) return;
  const input = $(button.dataset.target);
  const next = Number(input.value || 0) + Number(button.dataset.step);
  input.value = String(Math.min(Number(input.max), Math.max(Number(input.min), next)));
}

async function init() {
  setupTabs();
  $("plan-form").addEventListener("click", onStep);
  $("place-form").addEventListener("submit", onSearch);
  $("locate-btn").addEventListener("click", onLocate);
  $("plan-form").addEventListener("submit", onPlan);
  $("sample-btn").addEventListener("click", () => showPlan(fetchSamplePlan));
  $("print-btn").addEventListener("click", () => window.print());
  for (const button of document.querySelectorAll(".lang-btn")) {
    button.addEventListener("click", () => {
      saveLanguage(button.dataset.lang);
      applyLanguage(button.dataset.lang);
    });
  }

  const link = parseLink(location.search, location.hash);
  const preferred = link.lang ?? savedLanguage() ?? (navigator.language?.startsWith("hi") ? "hi" : "en");
  try {
    state.config = await fetchConfig();
  } catch (error) {
    showMessage($("form-error"), error.message);
  }
  applyLanguage(preferred);
  if (link.example) await openExample(link.tab);
}

/** Open the Delhi example, optionally on a given tab (shareable "#example/<tab>" links). */
async function openExample(tab) {
  await showPlan(fetchSamplePlan);
  if (tab && state.plan) selectTab($(`tab-${tab}`), false);
}

init();
