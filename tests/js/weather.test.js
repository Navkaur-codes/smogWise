import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import { WEATHER_URL, fetchWeather, pickWeather, weatherUrl } from "../../static/js/api.js";

const HOURLY = {
  time: ["2026-11-29T10:00", "2026-11-29T11:00"],
  wind_speed_10m: [3.5, 2.1],
  boundary_layer_height: [40, 55],
  temperature_2m: [14, 15.5],
  extra_column: [1, 2],
};

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

test("weatherUrl rounds coordinates for privacy and asks for the server's window", () => {
  const url = new URL(weatherUrl({ latitude: 28.613939, longitude: 77.209023 }));
  assert.equal(`${url.origin}${url.pathname}`, WEATHER_URL);
  assert.equal(url.searchParams.get("latitude"), "28.61");
  assert.equal(url.searchParams.get("longitude"), "77.21");
  assert.equal(url.searchParams.get("hourly"), "wind_speed_10m,boundary_layer_height,temperature_2m");
  assert.equal(url.searchParams.get("past_hours"), "23");
});

test("pickWeather keeps only expected, aligned columns", () => {
  const picked = pickWeather(HOURLY);
  assert.deepEqual(Object.keys(picked), ["time", "wind_speed_10m", "boundary_layer_height", "temperature_2m"]);
  assert.equal(pickWeather({ ...HOURLY, temperature_2m: [14] }), null);
  assert.equal(pickWeather({ time: HOURLY.time }), null);
  assert.equal(pickWeather(undefined), null);
});

test("fetchWeather returns the picked columns on success", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({ hourly: HOURLY }), { status: 200 });
  const weather = await fetchWeather({ latitude: 28.61, longitude: 77.21 });
  assert.deepEqual(weather.boundary_layer_height, [40, 55]);
});

test("fetchWeather never blocks a plan: errors and rate limits give null", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({ reason: "limit" }), { status: 429 });
  assert.equal(await fetchWeather({ latitude: 1, longitude: 2 }), null);
  globalThis.fetch = async () => {
    throw new TypeError("Failed to fetch");
  };
  assert.equal(await fetchWeather({ latitude: 1, longitude: 2 }), null);
  globalThis.fetch = async () => new Response("not json", { status: 200 });
  assert.equal(await fetchWeather({ latitude: 1, longitude: 2 }), null);
});
