/**
 * Shareable links: "?lang=hi" opens the page in Hindi, "#example" opens the Delhi example plan,
 * and "#example/community" (or another tab) opens it on that tab. Pure, so it is unit-tested in Node.
 */

import { LANGUAGES } from "./i18n.js";

export const TABS = ["routine", "indoor", "swaps", "community", "impact"];

/**
 * Read a shareable link.
 * @param {string} search location.search, e.g. "?lang=hi"
 * @param {string} hash location.hash, e.g. "#example/impact"
 * @returns {{lang: string|null, example: boolean, tab: string|null}}
 */
export function parseLink(search, hash) {
  const lang = new URLSearchParams(search).get("lang");
  const match = /^#example(?:\/(\w+))?$/.exec(hash);
  return {
    lang: LANGUAGES.includes(lang) ? lang : null,
    example: Boolean(match),
    tab: match && TABS.includes(match[1]) ? match[1] : null,
  };
}
