import assert from "node:assert/strict";
import { test } from "node:test";

import { TABS, parseLink } from "../../static/js/links.js";

test("plain links open nothing special", () => {
  assert.deepEqual(parseLink("", ""), { lang: null, example: false, tab: null });
});

test("?lang picks a supported language only", () => {
  assert.equal(parseLink("?lang=hi", "").lang, "hi");
  assert.equal(parseLink("?lang=fr", "").lang, null);
});

test("#example opens the example, optionally on a known tab", () => {
  assert.deepEqual(parseLink("", "#example"), { lang: null, example: true, tab: null });
  assert.equal(parseLink("?lang=hi", "#example/community").tab, "community");
  assert.equal(parseLink("", "#example/settings").tab, null);
  assert.equal(parseLink("", "#planner").example, false);
  assert.ok(TABS.includes("impact"));
});
