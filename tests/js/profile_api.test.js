import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import { NETWORK_ERROR, createPlan, requestJson, searchPlaces } from "../../static/js/api.js";
import { buildPlanRequest, placeName } from "../../static/js/profile.js";

const DELHI = { latitude: 28.61, longitude: 77.21, name: "New Delhi" };

test("buildPlanRequest converts form strings and checkboxes", () => {
  const body = buildPlanRequest(
    {
      adults: "2",
      children: "1",
      elderly: "",
      respiratory: "abc",
      commute_mode: "car_petrol",
      commute_km: "12.5",
      exercise: "morning",
      cooking_fuel: "lpg_png",
      heating: "none",
      room_m2: "",
      has_purifier: true,
    },
    DELHI,
    "hi",
  );
  assert.deepEqual(body.profile.household, { adults: 2, children: 1, elderly: 0, respiratory: 0, cardiac: 0, pregnant: 0 });
  assert.equal(body.profile.commute_km, 12.5);
  assert.equal(body.profile.room_m2, 12);
  assert.equal(body.profile.has_purifier, true);
  assert.equal(body.profile.has_n95, false);
  assert.deepEqual(body.location, DELHI);
  assert.equal(body.language, "hi");
});

test("work from home sends zero distance and an unnamed place sends null", () => {
  const body = buildPlanRequest({ commute_mode: "work_from_home", commute_km: "30" }, { latitude: 1, longitude: 2 }, "en");
  assert.equal(body.profile.commute_km, 0);
  assert.equal(body.location.name, null);
});

test("placeName skips empty and repeated parts", () => {
  assert.equal(placeName({ name: "New Delhi", admin1: "Delhi", country: "India" }), "New Delhi, Delhi, India");
  assert.equal(placeName({ name: "Delhi", admin1: "Delhi", country: null }), "Delhi");
});

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

function respondWith(status, body, contentType = "application/json") {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(typeof body === "string" ? body : JSON.stringify(body), {
      status,
      headers: { "content-type": contentType },
    });
  };
  return calls;
}

test("createPlan posts JSON and returns the plan", async () => {
  const calls = respondWith(200, { summary: "ok" });
  assert.deepEqual(await createPlan({ a: 1 }), { summary: "ok" });
  assert.equal(calls[0].url, "/api/plan");
  assert.equal(calls[0].options.method, "POST");
  assert.equal(calls[0].options.body, '{"a":1}');
});

test("searchPlaces encodes the query", async () => {
  const calls = respondWith(200, []);
  await searchPlaces("São Paulo & co");
  assert.equal(calls[0].url, "/api/geocode?q=S%C3%A3o%20Paulo%20%26%20co");
});

test("server errors surface the friendly detail message", async () => {
  respondWith(429, { detail: "Please wait a few minutes." });
  await assert.rejects(requestJson("/api/plan"), { message: "Please wait a few minutes." });
  respondWith(500, { detail: { nested: true } });
  await assert.rejects(requestJson("/api/plan"), { message: "Request failed (HTTP 500)." });
});

test("non-JSON responses and network failures get clear messages", async () => {
  respondWith(502, "<html>Bad gateway</html>", "text/html");
  await assert.rejects(requestJson("/api/plan"), /Unexpected response from the server \(HTTP 502\)/);
  globalThis.fetch = async () => {
    throw new TypeError("Failed to fetch");
  };
  await assert.rejects(requestJson("/api/plan"), { message: NETWORK_ERROR });
});
