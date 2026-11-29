# SmogWise — Urban Air Quality Assistant

**PromptWars Virtual · Challenge 6.** SmogWise is a GenAI assistant that helps families and communities get through severe winter smog and everyday urban air pollution. Choose a city (or use your location) and describe your household. SmogWise then reads the live air forecast, works out what is causing today's pollution and who in the home is most at risk, and produces a personalised plan with four parts:

- low-emission daily routines
- indoor air-quality hacks
- sustainable swaps
- community actions to take with neighbours, the RWA or the school

Every recommendation shows its **direct impact as a number**, and the server calculates those numbers itself. The AI is never trusted to supply them.

## The problem

Every winter, cities across North India sit under smog for weeks. Families get one headline AQI number and generic advice such as "avoid going out". What they actually need to know is more specific:

- *When* today is it safe for my child to play outside, or for me to run?
- Should I open the windows, and when?
- Does my coal heater or my car commute make it worse?
- How much does a purifier or a mask actually help?
- What can my neighbourhood do?

Pollution also changes with the season and the city. Traffic NO₂, construction dust, summer ozone, firecracker spikes and indoor smoke each need different advice.

## Chosen vertical

**Urban Air Quality Assistant**: families and communities facing severe winter smog and urban air pollution.

## Who it is for

- Households in polluted cities, especially those with children, older adults, pregnant women, or people with asthma/COPD or heart disease.
- Communities such as residents' welfare associations (RWAs) and neighbours, who can act together (for example, reporting open burning).
- Hindi and English speakers: both the interface and the AI-written plan are available in either language.

## What SmogWise does

| Challenge requirement | How SmogWise addresses it |
|---|---|
| **Navigate severe winter smog** | The headline index follows the official CPCB NAQI method (24 h / 8 h averages). Smog episodes are detected from PM2.5 plus a low mixing height and weak wind ("pollution trapped near the ground for 19 of the next 24 hours"). A 24-hour forecast highlights the **cleanest outdoor window** and the **best hour to air out the home**. |
| **…and urban air pollution** | Seven named detectors identify the likely source: winter smog, traffic (NO₂/CO), dust (PM2.5/PM10 ratio), ozone, industrial SO₂, short forecast spikes, and indoor smoke. Advice targets that source. For example, Mumbai on an ozone day gets "be active before 10:00", not Delhi's smog advice. |
| **Low-emission daily routines** | N95 use, shifting exercise to the clean window, indoor play for children, car air recirculation, avoiding rush hour, planning around spikes. |
| **Indoor air-quality hacks** | Sealing the home, timed airing, a purifier or a budget fan-plus-MERV-13 filter, kitchen exhaust, no incense or mosquito coils, wet-mopping on dust days. |
| **Sustainable alternatives** | LPG/PNG/induction instead of wood or kerosene, electric heating instead of an angithi, metro/bus, walking or cycling (only when the air allows), a work-from-home day, carpooling. |
| **…for families *and communities*** | A Community tab with actions to take together: report open burning (smog days) or uncovered construction dust (dust days) on the CPCB Sameer app, ask the school to move assemblies and sports indoors (families with children, poor air), and check on older neighbours (very poor air). |
| **Tailored to location** | Live Open-Meteo (CAMS) data for any city worldwide, through search or browser geolocation. Coordinates are rounded to about 1 km. |
| **Tailored to lifestyle** | Household make-up, commute mode and distance, exercise time, cooking fuel, heating, indoor smoke, and whether you own a purifier or N95s. All of these switch actions on or off and change their numbers. |
| **Clearly explain the direct impact** | Each item shows server-computed figures such as "80 % less PM2.5 breathed in", "90 % lower PM2.5 in that room", "2.4 cigarette-equivalents avoided per day" or "12 kg CO₂ per week". The Impact tab summarises the biggest wins. |

**Deliberate boundaries.** SmogWise is general wellness guidance, not medical advice. It never diagnoses or mentions medicines. Every plan carries a fixed disclaimer, and an urgent-symptoms note is added automatically when the AQI is "severe" and a high-risk person lives in the home.

## Approach & logic

The design rule is **decisions and numbers come from code, words come from AI**:

1. **Rules engine (deterministic, no AI)** in `app/engine/`:
   - `aqi.py`: CPCB NAQI sub-indices, category and dominant pollutant.
   - `sources.py`: pollution-source and inversion detection.
   - `risk.py`: a risk tier for each household group.
   - `windows.py`: the cleanest daylight windows.
   - `impact.py`: dose, cigarette-equivalence, purifier mass balance, and commute CO₂.
   - `actions/`: 24 explicit rules, one module per plan section (`routine.py`, `indoor.py`, `swaps.py`, `community.py`), that decide which actions apply today and attach their computed impacts. `catalog.py` assembles them.

   Every threshold and emission factor is a named constant with its source in `constants.py`.
2. **GenAI layer** (Groq, `openai/gpt-oss-120b`, JSON mode) in `app/ai/`:
   - The model receives the engine's facts and the action catalog as tagged JSON.
   - It chooses, orders and personalises actions **by `action_id`**, and writes the summary in the chosen language.
   - The prompt forbids it from inventing numbers (it may only repeat a figure that appears in the facts, such as the AQI) and treats all user-supplied text, including place names, as data rather than instructions.
3. **Grounding** (`app/ai/grounding.py`):
   - Unknown or duplicate ids are dropped, and each item is moved to the section its catalog entry belongs to.
   - The server attaches the impact numbers. The model's output schema has **no number fields at all**, so it cannot invent a statistic.
   - Invalid JSON gets one repair retry; after that, the user sees a friendly error.

## How it works

```mermaid
flowchart LR
  U[Browser: city + household] -->|POST /api/plan| API[FastAPI]
  API --> AQ[Open-Meteo air + weather<br/>parallel, cached 15 min]
  AQ --> EN[Rules engine<br/>NAQI · sources · risk · windows · impacts · catalog]
  EN --> LLM[Groq LLM<br/>picks & explains actions by id]
  LLM --> GR[Grounding<br/>verify ids · attach server numbers]
  EN --> GR
  GR --> R[Plan JSON] --> UI[Gauge · 24 h chart · tabs · impact cards]
```

A plan costs one LLM call (plus at most one repair). The Delhi example (`GET /api/plan/sample`) costs none.

## Tech stack

All of it is free to use:

- **Backend:** Python 3.12, FastAPI, Pydantic v2, httpx (async), Groq SDK.
- **Frontend:** plain HTML, CSS and ES modules, with no framework and no build step. Fonts (Fraunces and Inter, OFL) are self-hosted.
- **Data:** Open-Meteo Air Quality, Forecast and Geocoding APIs (no key needed).
- **AI:** Groq free tier, model `openai/gpt-oss-120b`.
- **Quality and hosting:** pytest, ruff, the Node built-in test runner, GitHub Actions, and Render's free plan.

## Project structure

```
app/
  main.py          app factory, lifespan (shared HTTP client), error handlers
  api.py           thin routes · pipeline.py  fetch → analyse → generate → ground
  config.py        all settings and limits · schemas.py  every data contract
  middleware.py    CSP + security headers, body-size guard, gzip · rate_limit.py
  data/            Open-Meteo clients (air, geocode), TTL cache, safe HTTP helper
  engine/          constants, aqi, sources, risk, windows, impact, catalog, analysis
    actions/       context, routine, indoor, swaps, community (one rule module per plan section)
  ai/              prompts, llm_client (Groq + mock), grounding
static/            index.html, styles.css, fonts/, js/ (main, api, render, forecast, format, i18n, profile, tabs, dom)
samples/           delhi_air.json (recorded data), mock_llm_output.json, sample_plan.json
scripts/           make_sample_plan.py
tests/             pytest suites + tests/js (Node)
```

## Run locally

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt
cp .env.example .env              # defaults: LLM_MODE=mock, AQ_MODE=live
uvicorn app.main:app --reload     # open http://localhost:8000
```

**Shareable links.** `/#example` opens the Delhi example, `/#example/community` (or `routine`, `indoor`, `swaps`, `impact`) opens it on that tab, and `?lang=hi` opens the site in Hindi.

**Mock mode vs. live AI.** `LLM_MODE=mock` (the default) uses pre-written text for each action, so you can develop without spending any quota. The air data and every number are still real. To use live AI, set `LLM_MODE=groq` and add `GROQ_API_KEY` from console.groq.com (free). `AQ_MODE=fixture` replays the recorded Delhi data, so it works fully offline.

To regenerate the example plan, run `python -m scripts.make_sample_plan [--live] [--language hi]`. The committed example is a real Groq-written plan for a Delhi family, saved from the live service.

## Quality checks

```bash
ruff check . && ruff format --check .
pytest --cov          # 221 tests, 100 % line + branch coverage (gate: 95 %)
npm test              # 27 frontend unit tests (Node built-in runner, no dependencies)
```

The tests never touch the network or need a key. They use fixture air data, `httpx.MockTransport`, and a fake Groq client. CI runs every check on each push.

## Deploy on Render

1. Push to GitHub, then in Render choose **New → Blueprint** and select the repository. It reads `render.yaml`.
2. Enter `GROQ_API_KEY` when prompted. It is stored as a secret and never committed.
3. The health check is at `/api/health`.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Liveness check |
| GET | `/api/config` | Limits and option lists for the UI |
| GET | `/api/geocode?q=` | City search (2–80 characters, rate-limited) |
| POST | `/api/plan` | `{location, profile, language}` → plan (rate-limited) |
| GET | `/api/plan/sample` | Recorded Delhi example (a real plan saved from the live service); no AI or network calls |

| Status | Meaning |
|---|---|
| 400 | A field is invalid; the message names the field but never echoes its value |
| 411 / 413 | Body size missing or too large; rejected before the body is read |
| 429 | Rate limit reached |
| 502 | The AI reply could not be used, even after a repair attempt |
| 503 | Air data unavailable, or live AI selected without a key |

## Security & privacy

- **Strict security headers:**
  - CSP: `default-src 'self'`, no inline script or style, `font-src 'self'`, `connect-src 'self' https://api.open-meteo.com`, `frame-ancestors 'none'`.
  - HSTS, nosniff, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, COOP and CORP.
  - Permissions-Policy allowing geolocation only for this site.
- **Input validation:** Pydantic models with enums, ranges and `extra="forbid"`. Request bodies over 16 KB are rejected before they are read. Per-IP rate limits are 6 plans per 10 minutes and 30 searches per minute. The visitor IP comes from a header set by a trusted proxy that overwrites any client value (`CLIENT_IP_HEADER`, `cf-connecting-ip` on Render behind Cloudflare), never from `X-Forwarded-For`, which visitors can forge to dodge the limit (`client_ip` in `rate_limit.py`, with a test that forges it).
- **Prompt-injection defence:**
  - User text is placed in tagged data blocks that the prompt declares to be data, not instructions.
  - The model can only reference catalog ids, and the server checks every one.
- **Browser-supplied weather:** Render's free plan shares outgoing IPs, and Open-Meteo's free weather API can hit its daily limit for that IP. So the visitor's browser fetches hourly wind and mixing height itself, on its own quota, and sends it with the plan request. The server treats it as untrusted:
  - every value is range-checked, the columns must line up, and at most 96 hours are accepted (`ClientWeather` in `schemas.py`)
  - it is used only for that request and **never cached**, so one visitor cannot change another's plan
  - trusted server-fetched weather is preferred whenever it is available
  - if the browser can't fetch it, the server tries itself; if that fails too, the plan is built without the inversion check
- **Safe errors:** API docs pages are disabled. Every error message is user-safe, and a catch-all returns a generic 500.
- **XSS:** the frontend renders all model text with `textContent`, never `innerHTML`.
- **Privacy:**
  - Coordinates are rounded to 2 decimals (about 1 km), both on the server and in the browser's own weather request to Open-Meteo. No other data is sent there.
  - Nothing is stored, and logs contain metadata only (category, counts, latency), never profiles.
  - The language choice is the only thing kept in `localStorage`.
- **Supply chain:** exactly pinned dependencies, ruff's bandit rules (`S`), and least-privilege CI (`contents: read`).

## Efficiency

- Air and weather are fetched in parallel through one shared `httpx.AsyncClient`, with a bounded 15-minute TTL cache per rounded location (only the server's own responses are cached). Geocoding is cached for 24 hours.
- Transient upstream failures (429, 5xx, timeouts) get one retry after 1 second, and the cause is logged as metadata.
- Each plan makes one LLM call, using a pooled `AsyncGroq` client. Output size is capped: list lengths in the schema, plus a token budget.
- Fixtures, the sample plan and settings are parsed once and cached. Rate-limiter memory is bounded.
- Responses are gzip-compressed. The frontend has no build step, and the fonts total about 66 KB.
- `Cache-Control` by path (`cache_control_for` in `middleware.py`): fonts are cached for a year (`immutable`); pages, styles and scripts use `no-cache`, so browsers keep them but revalidate with the ETag (a cheap 304) and a redeploy is never half-cached; API responses are `no-store` because plans contain household details.

## Accessibility

- **Page structure:** semantic landmarks, a skip link, `lang` switching (en/hi), and labelled form controls in fieldsets with legends.
- **Tabs:** WAI-ARIA pattern with arrow, Home and End keys and roving tabindex.
- **Announcements:**
  - Live regions for search status, loading and errors.
  - `aria-busy` while a plan is being built.
  - Focus moves to the results heading.
- **Chart:** has `title` and `desc`, plus an equivalent data table.
- **Language marking:** AI-written text (titles, reasons, summary) carries `lang` set to the plan's language, so screen readers switch voice correctly even when the plan is in Hindi and the interface is in English, or the reverse.
- **Colour:** it is never the only signal; every band, risk and window has a text label. Contrast is audited to WCAG AA in light, dark and hero themes, with the ratios recorded in `styles.css`.
- **Preferences and sizing:** support for `prefers-reduced-motion`, `forced-colors` and print. Touch targets are at least 44 px, and the layout is responsive down to 360 px.

## Assumptions & limitations

- **Data sources:** air data comes from Open-Meteo's CAMS model forecasts (about 10–40 km resolution), not from ground monitoring stations. Street-level conditions can differ.
- **Forecast index:** the headline NAQI uses CPCB averaging over recent model hours. The hourly forecast strip uses single-hour values as an indicative index.
- **Impact estimates:** these are estimates from published average factors (US EPA breathing rates, Berkeley Earth's cigarette-equivalence, India GHG Program emission factors, typical purifier CADR and home air-exchange rates). Sources are cited in `app/engine/constants.py`. Real results vary by home, mask fit and vehicle.
- **Source detection:** the source detectors are transparent heuristics, not a formal source-apportionment study.
- **Mock mode:** it writes English text only. Hindi plan text needs live AI mode.

## How this maps to the evaluation criteria

| Criterion | Evidence |
|---|---|
| **Code quality** | Single-purpose modules (action rules split by plan section, each under 150 lines); thin routes plus `pipeline.py`; an app factory; typed Pydantic contracts in `schemas.py`; every constant named and sourced; docstrings and JSDoc throughout; ruff with complexity ≤ 10; no dead code |
| **Problem statement alignment** | Each phrase of the challenge mapped to a feature in the table above, including a Community section for "families and communities"; smog *and* six other pollution situations; per-household risk; server-computed impact for every recommendation; English and Hindi |
| **Security** | `middleware.py` (CSP and headers, size guard), `rate_limit.py`, `schemas.py` (`extra="forbid"`, ranges), `ai/prompts.py` (injection rules), `ai/grounding.py`, `textContent`-only rendering, secrets kept in env |
| **Efficiency** | `data/cache.py`, parallel fetches in `data/air_quality.py`, shared clients, one LLM call per plan, gzip, `Cache-Control` by path, cached fixtures, no frontend build |
| **Testing** | 221 pytest tests at 100 % line and branch coverage (gate 95 %); 27 Node tests; no network or key needed; CI on every push |
| **Accessibility** | `index.html` landmarks and labels, ARIA tabs (`tabs.js`), live regions, `lang` on AI text, chart table alternative, audited contrast, reduced-motion, forced-colours and print styles, Hindi UI |

## Future work

- Blend in ground-station readings (CPCB CAAQMS) where a station is nearby.
- Push alerts when tomorrow's forecast crosses a family's risk threshold.
- More Indian languages, and a shareable RWA "community plan".

## License

MIT, see [LICENSE](LICENSE). Fonts: SIL Open Font License 1.1 (`static/fonts/OFL-*.txt`).
