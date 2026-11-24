# AI Multi-Platform Prospect Discovery API

A **FastAPI** service that turns a natural-language query such as
*"Football lovers in Washington DC in USA"* into a structured list of **real,
publicly discoverable prospects** across multiple platforms.

It uses an **LLM** to understand the query and judge relevance, and an
**authorized web-search source** (Google Programmable Search) to discover
public profiles — then consolidates duplicate profiles into one prospect and
extracts publicly published contact details.

> **Responsible-use design.** This project never scrapes gated/authenticated
> pages, never bypasses platform authentication, and **never fabricates**
> names, profile links, emails or phone numbers. Every link it returns comes
> from an authorized search result or a page the prospect published publicly.
> When a source isn't configured or a platform can't be integrated, it says so
> in the response instead of inventing data.

---

## Table of contents

1. [What it does](#what-it-does)
2. [Quick start](#quick-start)
3. [Getting the API keys (both free)](#getting-the-api-keys-both-free)
4. [API usage](#api-usage)
5. [Sample response](#sample-response)
6. [Supported platforms & discovery method](#supported-platforms--discovery-method)
7. [How it works (pipeline)](#how-it-works-pipeline)
8. [LLM platform & model research](#llm-platform--model-research)
9. [Project structure](#project-structure)
10. [Testing](#testing)
11. [Deployment](#deployment)
12. [Security & responsible use](#security--responsible-use)
13. [Evaluation-criteria mapping](#evaluation-criteria-mapping)

---

## What it does

- **Section 1 — Query understanding.** An LLM extracts `interest`, `audience`,
  `location` (city / state / country) and `target_type` from free text. A
  deterministic fallback parser keeps the service working if no LLM key is set.
- **Section 2 — Multi-platform discovery.** Independent modules for Google,
  LinkedIn, X, YouTube, Instagram, Facebook, Threads and WhatsApp discover
  public profiles via authorized search, each isolated so one platform's
  failure never breaks the rest.
- **Section 3 — Consolidation.** Profiles belonging to the same person/business
  are merged into a single prospect using name + handle identity signals, with
  guards against merging different people who share a common name.
- **Section 4 — Public contact discovery.** Emails, phone numbers and WhatsApp
  click-to-chat links are extracted from a prospect's own public pages, each
  validated (email format + libphonenumber) and included inside `social_link`.
- **Section 5 — Relevance & filtering.** Every prospect gets an evidence-based
  relevance score; prospects are never confirmed on name alone.

---

## Quick start

> Requires **Python 3.10+** (developed and tested on 3.14).

```bash
# 1. Clone and enter the project
git clone <your-fork-url> ai-prospect-discovery
cd ai-prospect-discovery

# 2. Create a virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure keys
cp .env.example .env          # then edit .env (see next section)

# 5. Run (port 4000, as required)
uvicorn app.main:app --host 0.0.0.0 --port 4000

# 6. Open the interactive docs
#    http://localhost:4000/docs
```

The API runs **without keys** too — it will parse the query with the fallback
parser and return an empty prospect list plus a clear warning (it will not
invent prospects). Add the two free keys below to get live results.

---

## Getting the API keys (both free)

### 1. Gemini (LLM) — free tier

1. Go to <https://aistudio.google.com/app/apikey>.
2. Click **Create API key** (no billing required for the free tier).
3. Put it in `.env` as `GEMINI_API_KEY=...`.

### 2. Google Programmable Search (discovery) — free 100 queries/day

1. **Create a search engine:**
   <https://programmablesearchengine.google.com/controlpanel/all> → **Add** →
   under *"What to search"* choose **Search the entire web** → create it, then
   copy the **Search engine ID** (`cx`) into `.env` as `GOOGLE_SEARCH_CX=...`.
2. **Enable the API + get a key:** in Google Cloud Console enable the
   *Custom Search API*, create an API key, and put it in `.env` as
   `GOOGLE_SEARCH_API_KEY=...`.
   Docs: <https://developers.google.com/custom-search/v1/introduction>

To use OpenAI or Anthropic instead of Gemini, set `LLM_PROVIDER=openai` (or
`anthropic`) and the matching key in `.env`. No code change is needed.

---

## API usage

### Endpoint

```http
POST http://localhost:4000/prospect-discovery
Content-Type: application/json
```

### Request body

```json
{ "query": "Football lovers in Washington DC in USA" }
```

### cURL

```bash
curl -X POST http://localhost:4000/prospect-discovery \
  -H "Content-Type: application/json" \
  -d '{"query": "Digital marketing agency owners in New York USA"}'
```

Other endpoints: `GET /` (service info), `GET /health`, `GET /docs` (Swagger UI).

### Test queries (from the assessment)

| # | Query |
|---|-------|
| 1 | Football lovers in Washington DC in USA |
| 2 | Digital marketing agency owners in New York USA |
| 3 | Startup founders in London UK |
| 4 | Cricket lovers in Ahmedabad India |
| 5 | Restaurant owners in Dubai UAE |

---

## Sample response

### Discovery with keys configured (illustrative shape)

The `name`, `location` and `social_link` contract matches the assessment
exactly; `relevance`, `relevance_reason`, `platform_notes` and `warnings` are
additive transparency fields.

```json
{
  "success": true,
  "query": "Football lovers in Washington DC in USA",
  "understood_as": {
    "interest": "Football",
    "audience": "Football lovers",
    "location": { "city": "Washington DC", "state": "District of Columbia", "country": "United States" },
    "target_type": "individual",
    "keywords": ["football", "washington dc", "fan"]
  },
  "total_prospects": 1,
  "prospects": [
    {
      "name": "John Smith",
      "location": "Washington DC, United States",
      "social_link": [
        { "platform": "LinkedIn", "link": "https://www.linkedin.com/in/<handle>", "verified": true },
        { "platform": "X", "link": "https://x.com/<handle>", "verified": true },
        { "platform": "Website", "link": "https://<personal-site>", "verified": true },
        { "platform": "Email", "link": "mailto:<public-email>", "verified": true },
        { "platform": "WhatsApp", "link": "https://wa.me/<public-number>", "verified": true }
      ],
      "relevance": 0.86,
      "relevance_reason": "location match: washington, dc; interest match: Football; public contact(s) found"
    }
  ],
  "platform_notes": {
    "LinkedIn": "3 profile(s) found. Discovered via Google Programmable Search scoped to linkedin.com/in public profiles...",
    "Instagram": "0 profile(s) found. ...",
    "WhatsApp": "1 profile(s) found. Public WhatsApp click-to-chat links..."
  },
  "warnings": []
}
```

> Links are shown as placeholders here because real results depend on live
> search data at request time. Run the service with keys to get real values.

### Discovery without keys (verified actual output)

```json
{
  "success": true,
  "query": "Football lovers in Washington DC in USA",
  "understood_as": {
    "interest": "Football", "audience": "Football lovers",
    "location": { "city": "Washington DC", "state": null, "country": "United States" },
    "target_type": "individual", "keywords": ["Football", "lovers"]
  },
  "total_prospects": 0,
  "prospects": [],
  "platform_notes": {
    "LinkedIn": "skipped: search provider not configured",
    "...": "..."
  },
  "warnings": [
    "LLM not configured: query understood with the deterministic fallback parser (reduced accuracy).",
    "Search provider not configured (GOOGLE_SEARCH_API_KEY / GOOGLE_SEARCH_CX missing): no live discovery performed. Configure the keys in .env to return real prospects. No prospects are fabricated."
  ]
}
```

---

## Supported platforms & discovery method

Per the assessment's instruction to *"Document any platform that could not be
integrated and explain the limitation"* — here is exactly how each platform is
handled and why.

| Platform | Integration method | Notes / limitations |
|---|---|---|
| **Google** | Google Programmable Search (general web) | Discovery source. Social/aggregator domains are filtered out so results resolve to a prospect's **own website**, surfaced as a `Website` link — not generic search URLs. |
| **LinkedIn** | Authorized search scoped to `linkedin.com/in/` | No public profile-search API exists and scraping violates LinkedIn ToS, so only public profiles already indexed by the search engine are surfaced. |
| **X (Twitter)** | Authorized search scoped to `x.com` / `twitter.com` | The X API's free tier has no user-search; posts and reserved paths are filtered, keeping only `/<handle>` profiles. |
| **YouTube** | Authorized search scoped to channel/handle URLs | The YouTube Data API could be added for richer channel metadata; search covers `/@handle`, `/channel/`, `/c/`, `/user/`. |
| **Instagram** | Authorized search scoped to `instagram.com` | The Graph API only exposes owned/business accounts, so public search is used. Post/reel paths filtered out. |
| **Facebook** | Authorized search scoped to `facebook.com` | Graph API requires app review for public data; public vanity/`profile.php`/`/people/` pages are surfaced via search. |
| **Threads** | Authorized search scoped to `threads.net/@handle` | No public API yet; profiles discovered via search, post URLs excluded. |
| **WhatsApp** | Public click-to-chat link discovery | WhatsApp has no profile network. Only public `wa.me` / `chat.whatsapp.com` links that owners published are discovered. No messages are sent, no groups joined. |
| **Email / Phone** | Deterministic extraction from public pages | Pulled from `mailto:`/`tel:` links and page text on a prospect's own site; validated (regex + libphonenumber). Returned inside `social_link`. |

**Design choice:** a single authorized discovery backend (Google Programmable
Search with `site:` filters) powers all social platforms. This is ToS-friendly,
keeps the architecture simple, and is easy to extend — each platform is an
independent module, and new ones just add a `BasePlatform` subclass to the
registry.

**Platform labels in `social_link`.** All nine assessment-defined names are
used verbatim (`Google`, `LinkedIn`, `X`, `YouTube`, `Instagram`, `WhatsApp`,
`Facebook`, `Email`, `Threads`). Two labels are added as deliberate extensions:
`Website` (a prospect's own site discovered via Google — kept distinct from a
raw `Google` search URL, per the rule that Google results must resolve to real
profiles) and `Phone` (Section 4 requires phone numbers inside `social_link`
but defines no label for them, so a `Phone` entry carries a `tel:` link).

---

## How it works (pipeline)

```
User query
  → Query understanding (LLM, with deterministic fallback)
  → Per-platform discovery (parallel, failure-isolated, site:-scoped search)
  → Consolidation (union-find on name + handle identity signals)
  → Relevance scoring (deterministic evidence + optional LLM refinement)
  → Public contact extraction (SSRF-guarded fetch of own pages)
  → Pydantic-validated structured JSON
```

Platform discovery runs concurrently with `asyncio.gather`, each platform
wrapped so a failure/timeout/quota error is logged and reported in
`platform_notes` rather than failing the request.

---

## LLM platform & model research

**Objective:** accurate query understanding + relevance classification, fast
response, low cost, reliable structured JSON.

### A. Platform comparison

> ⚠️ **Pricing/limits below are estimates compiled in early 2026 and should be
> re-verified against each provider's live pricing page.** Response speed and
> accuracy notes are *estimates*, not formal benchmarks for this workload.

| Criteria | **Google Gemini 2.0 Flash** | **OpenAI GPT-4o-mini** | **Anthropic Claude 3.5 Haiku** |
|---|---|---|---|
| Input price (/1M tok) | ~$0.10 | ~$0.15 | ~$0.80 |
| Output price (/1M tok) | ~$0.40 | ~$0.60 | ~$4.00 |
| Context window | ~1,000,000 | ~128,000 | ~200,000 |
| Response speed | Very fast | Fast | Fast |
| Structured JSON | Native JSON mode (`responseMimeType`) | Native `json_object` mode | Strong (prompted JSON) |
| Free tier | **Yes** (generous) | No | No |
| Query-understanding quality | Strong | Strong | Strong |
| Suitability here | **Best fit** | Good alternative | Good, higher cost |

### B. Best model selection — **Google Gemini 2.0 Flash**

Chosen because it combines the **lowest cost**, a **free tier** (so the public
demo costs nothing), a **native JSON mode** for reliable structured output, and
a very large context window for passing cleaned search snippets. Query
understanding and relevance classification here are not reasoning-heavy, so a
fast "flash"-class model is the right tool.

### C. Cost optimization (implemented)

- **Deterministic first, LLM second.** URL filtering, email/phone validation,
  name normalization and dedup are pure Python — zero tokens.
- **Query-result caching** per request batch avoids duplicate search calls.
- **Bounded LLM relevance pass** only re-ranks prospects that already have a
  public-text signal, and truncates evidence to ~400 chars each.
- **One LLM call for understanding + one batched call for relevance** — not one
  call per prospect.
- **`USE_LLM_RELEVANCE=false`** disables the LLM relevance pass entirely for a
  pure deterministic (free) mode.

### D. Final recommendation

| Item | Value |
|---|---|
| Recommended provider / model | **Google Gemini 2.0 Flash** |
| Estimated input tokens / request | ~3,000–6,000 (understanding + batched relevance) |
| Estimated output tokens / request | ~1,000–2,000 |
| **Estimated LLM cost / request** | **~$0.001–0.002** (sub-cent) |
| Dominant cost | **Google Search API** (free ≤100 q/day, then ~$5 / 1,000 queries; ~8–11 searches/request) |
| Expected response time | ~3–8 s (mostly network I/O across platform searches) |
| Fallback model | OpenAI GPT-4o-mini (set `LLM_PROVIDER=openai`) |
| Balancing approach | Deterministic validation wherever possible; a cheap flash model only for language understanding + borderline relevance; cache + batch to minimize calls. |

---

## Project structure

```
ai-prospect-discovery/
├── app/
│   ├── main.py                     # FastAPI app, routes, error handling
│   ├── config.py                   # env-based settings (pydantic-settings)
│   ├── schemas.py                  # Pydantic request/response models
│   ├── services/
│   │   ├── query_service.py        # Section 1: NL query understanding (+fallback)
│   │   ├── search_service.py       # Google Programmable Search client
│   │   ├── prospect_service.py     # pipeline orchestrator
│   │   ├── profile_extractor.py    # Section 4: public contact extraction
│   │   ├── deduplication_service.py# Section 3: consolidation (union-find)
│   │   ├── relevance_service.py    # Section 5: relevance scoring/filtering
│   │   └── llm_service.py          # provider-agnostic LLM (Gemini/OpenAI/Anthropic)
│   ├── platforms/                  # Section 2: one independent module per platform
│   │   ├── base.py  google.py  linkedin.py  x_platform.py  youtube.py
│   │   ├── instagram.py  facebook.py  threads.py  whatsapp.py
│   └── utils/
│       ├── validators.py           # URL/SSRF, email & phone validation
│       └── normalizers.py          # name/handle normalization
├── tests/
│   └── test_prospect_discovery.py  # 15 offline unit + API tests
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Testing

```bash
pytest -q
```

All 15 tests run **fully offline** (no keys, no network) and cover: email/phone
validation, **SSRF protection**, name/handle normalization, per-platform URL
filtering, duplicate consolidation (including the "don't merge different people"
guard), the fallback query parser, relevance scoring, LLM JSON extraction, and
the API contract — including the rule that a keyless request returns **zero
fabricated prospects**.

---

## Deployment

The app is a standard ASGI service. On **Render / Railway / Fly.io**:

- **Build:** `pip install -r requirements.txt`
- **Start:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Env vars:** set `GEMINI_API_KEY`, `GOOGLE_SEARCH_API_KEY`,
  `GOOGLE_SEARCH_CX` (and optionally `LLM_PROVIDER`) in the dashboard — never
  commit them.

Then share: live demo URL, `…/prospect-discovery` endpoint, and `…/docs`.

---

## Security & responsible use

- **No fabrication.** Names, links, emails and phones are only ever returned
  when found via an authorized source; otherwise the field/record is omitted.
- **Public data only.** No authentication is bypassed and no private/gated
  profiles are accessed.
- **SSRF protection.** Every outbound page fetch is validated: only `http(s)`,
  and hostnames resolving to private/loopback/link-local/reserved IPs
  (localhost, `127.0.0.1`, `10.*`, `192.168.*`, `169.254.*`, …) are blocked.
- **Secrets stay out of git.** `.env` is git-ignored; only `.env.example`
  (keyless) is committed.
- **Validation.** Emails are regex-checked (with noise-domain filtering) and
  phone numbers validated with Google's libphonenumber (E.164 output).
- **Graceful degradation.** Missing keys, quota (HTTP 429), timeouts and
  per-platform failures produce warnings/notes, not crashes.

This tool is intended for legitimate **B2B lead generation / prospect research**
on publicly available information, and respects platform terms by discovering
only through authorized search rather than scraping.

---

## Evaluation-criteria mapping

| Criteria (marks) | Where |
|---|---|
| NL query understanding (15) | `services/query_service.py` (LLM + fallback) |
| Multi-platform discovery (25) | `platforms/*`, `services/search_service.py` |
| Prospect relevance & accuracy (15) | `services/relevance_service.py` (evidence-based) |
| Duplicate detection & consolidation (10) | `services/deduplication_service.py` |
| Public profile & contact validation (10) | `services/profile_extractor.py`, `utils/validators.py` |
| Structured JSON output & API design (10) | `schemas.py`, `main.py` |
| LLM research & cost optimization (10) | this README + `services/llm_service.py` |
| Code quality, error handling & docs (5) | throughout, `tests/`, this README |
