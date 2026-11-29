/**
 * Turns form values into the POST /api/plan body. Pure: no DOM access, so it is unit-tested in Node.
 */

export const GROUPS = ["adults", "children", "elderly", "respiratory", "cardiac", "pregnant"];
const CHECKBOXES = ["indoor_smoke", "has_purifier", "has_n95"];

function toInt(value) {
  const number = Number.parseInt(value, 10);
  return Number.isFinite(number) ? number : 0;
}

function toFloat(value, fallback) {
  const number = Number.parseFloat(value);
  return Number.isFinite(number) ? number : fallback;
}

/**
 * Build the request body.
 * @param {Record<string, string|boolean>} values form values keyed by input name (checkboxes as booleans)
 * @param {{latitude:number, longitude:number, name?:string}} location chosen place
 * @param {"en"|"hi"} language plan language
 */
export function buildPlanRequest(values, location, language) {
  const household = Object.fromEntries(GROUPS.map((group) => [group, toInt(values[group])]));
  const profile = {
    household,
    commute_mode: values.commute_mode,
    commute_km: values.commute_mode === "work_from_home" ? 0 : toFloat(values.commute_km, 0),
    exercise: values.exercise,
    cooking_fuel: values.cooking_fuel,
    heating: values.heating,
    room_m2: toFloat(values.room_m2, 12),
  };
  for (const name of CHECKBOXES) profile[name] = Boolean(values[name]);
  return {
    location: { latitude: location.latitude, longitude: location.longitude, name: location.name ?? null },
    profile,
    language,
  };
}

/** "New Delhi, Delhi, India" from a geocoder result, skipping empty or repeated parts. */
export function placeName(result) {
  const parts = [result.name, result.admin1, result.country].filter(Boolean);
  return [...new Set(parts)].join(", ");
}
