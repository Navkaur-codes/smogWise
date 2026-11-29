import assert from "node:assert/strict";
import { test } from "node:test";

import { label, labelGroups, pickLanguage, stringKeys, t } from "../../static/js/i18n.js";

test("Hindi covers every English UI string", () => {
  assert.deepEqual(stringKeys("hi").sort(), stringKeys("en").sort());
});

test("Hindi covers every enum label group and value", () => {
  const en = labelGroups("en");
  const hi = labelGroups("hi");
  for (const [group, values] of Object.entries(en)) {
    if (group === "unit") continue; // English shows the server's units as-is
    assert.deepEqual(Object.keys(hi[group]).sort(), Object.keys(values).sort(), group);
  }
});

test("t fills placeholders and leaves unknown ones visible", () => {
  assert.equal(t("en", "chosen", { name: "Pune" }), "Selected: Pune");
  assert.equal(t("en", "chosen"), "Selected: {name}");
  assert.match(t("hi", "chosen", { name: "Pune" }), /Pune/);
});

test("t falls back to English, then to the key", () => {
  assert.equal(t("fr", "search"), "Search");
  assert.equal(t("en", "no.such.key"), "no.such.key");
});

test("label falls back to the raw value for unknown enums", () => {
  assert.equal(label("hi", "category", "poor"), "ख़राब");
  assert.equal(label("en", "category", "apocalyptic"), "apocalyptic");
  assert.equal(label("en", "unit", "cig/day"), "cig/day");
  assert.equal(label("hi", "unit", "cig/day"), "सिगरेट/दिन");
});

test("pickLanguage only accepts supported languages", () => {
  assert.equal(pickLanguage("hi"), "hi");
  assert.equal(pickLanguage("de"), "en");
  assert.equal(pickLanguage(undefined), "en");
});
