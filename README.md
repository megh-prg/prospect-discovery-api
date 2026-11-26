# Prospect Discovery API

A FastAPI service that takes a natural-language query like
`Football lovers in Washington DC in USA` and returns a list of public prospects
across several platforms as JSON.

It uses an LLM to read the query and judge relevance, and Google Programmable
Search to find public profiles. Profiles that belong to the same person are
merged into one record, and public contact details (email, phone, WhatsApp) are
pulled from the person's own public pages.

A note on how it works: it does not scrape logged-in or private pages, and it
does not make up names, links, emails or phone numbers. Everything it returns
comes from a search result or a page that was already public. If a key is
missing or a platform can't be searched, the response says so instead of
inventing data.

## Contents

1. [What it does](#what-it-does)
2. [Quick start](#quick-start)
3. [API keys](#api-keys)
4. [Using the API](#using-the-api)
5. [Example response](#example-response)
6. [Platforms and how each one is searched](#platforms-and-how-each-one-is-searched)
7. [How the pipeline works](#how-the-pipeline-works)
8. [LLM comparison and model choice](#llm-comparison-and-model-choice)
9. [Project layout](#project-layout)
10. [Tests](#tests)
11. [Deployment](#deployment)
12. [Notes on safety](#notes-on-safety)

## What it does

- Reads the query and pulls out interest, audience, location (city/state/country)
  and whether you're looking for people or businesses. If no LLM key is set it
  falls back to a simpler rule-based parser.
- Searches Google, LinkedIn, X, YouTube, Instagram, Facebook, Threads and
  WhatsApp for matching public profiles. Each platform is its own module, so if
  one fails the rest keep working.
- Merges profiles that look like the same person (same name plus matching
  handle) into a single prospect, while trying not to merge two different people
  who happen to share a name.
- Extracts public email, phone and WhatsApp links from a prospect's own pages,
  validates them, and puts them in the `social_link` array.
- Scores each prospect on how well it matches the query and drops the weak ones.
  It won't mark someone a match on name alone.

## Quick start

Needs Python 3.10 or newer (built on 3.14).

```bash
git clone <your-repo-url> ai-prospect-discovery
cd ai-prospect-discovery

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env   # then add your keys

uvicorn app.main:app --host 0.0.0.0 --port 4000
```

Open http://localhost:4000/docs for the interactive docs.

It runs without keys too. In that case it parses the query and returns an empty
list with a warning that the search provider isn't set up. It will not invent
prospects.

## API keys

Two keys are needed for live results, both have a free tier.

Gemini (the LLM):

1. Go to https://aistudio.google.com/app/apikey
2. Create a key (no billing needed for the free tier).
3. Put it in `.env` as `GEMINI_API_KEY`.

Search (the discovery source) - pick one with `SEARCH_PROVIDER`:

Option A, `SEARCH_PROVIDER=google_cse` - Google Programmable Search:

1. Create a search engine at
   https://programmablesearchengine.google.com/controlpanel/all, pick
   "Search the entire web", and copy the engine id into `.env` as
   `GOOGLE_SEARCH_CX`.
2. Enable the Custom Search API in Google Cloud Console, make an API key, and
   put it in `.env` as `GOOGLE_SEARCH_API_KEY`.

Option B, `SEARCH_PROVIDER=serpapi` - SerpAPI (free 100 searches/month, no
card):

1. Sign up at https://serpapi.com and copy the key from
   https://serpapi.com/manage-api-key into `.env` as `SERPAPI_API_KEY`.

Both providers return the same result shape, so nothing downstream changes.
Google CSE needs an API key and an engine id and is enabled per Google Cloud
project; SerpAPI needs one key and runs Google search on its own
infrastructure, which is handy when a Google project cannot get Custom Search
access.

To use OpenAI or Anthropic instead, set `LLM_PROVIDER=openai` (or `anthropic`)
and the matching key. No code change needed.

## Using the API

```http
POST http://localhost:4000/prospect-discovery
Content-Type: application/json

{ "query": "Football lovers in Washington DC in USA" }
```

```bash
curl -X POST http://localhost:4000/prospect-discovery \
  -H "Content-Type: application/json" \
  -d '{"query": "Digital marketing agency owners in New York USA"}'
```

Other routes: `GET /` for service info, `GET /health`, `GET /docs`.

Test queries from the assignment:

1. Football lovers in Washington DC in USA
2. Digital marketing agency owners in New York USA
3. Startup founders in London UK
4. Cricket lovers in Ahmedabad India
5. Restaurant owners in Dubai UAE

## Example response

With keys set (shape only, links are placeholders since real values depend on
live search at request time):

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
  "platform_notes": { "LinkedIn": "3 profile(s) found. ...", "Instagram": "0 profile(s) found. ..." },
  "warnings": []
}
```

Without keys (actual output):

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
  "platform_notes": { "LinkedIn": "skipped: search provider not configured" },
  "warnings": [
    "LLM not configured: query understood with the deterministic fallback parser (reduced accuracy).",
    "Search provider 'google_cse' not configured (GOOGLE_SEARCH_API_KEY / GOOGLE_SEARCH_CX missing): no live discovery performed. Configure the keys in .env to return real prospects. No prospects are fabricated."
  ]
}
```

## Platforms and how each one is searched

The assignment asks to document how each platform is handled and to note any
that can't be integrated directly. None of these networks offer a free public
profile-search API, and scraping them is against their terms, so discovery goes
through Google Programmable Search with `site:` filters. Only pages that are
already public and indexed show up.

| Platform | How it's searched | Notes |
|---|---|---|
| Google | General web search | Used as the discovery source. Social and directory domains are filtered out so a result points to the person's own website, returned as a `Website` link, not a raw search URL. |
| LinkedIn | Search scoped to `linkedin.com/in/` | No public profile-search API; only indexed public profiles. |
| X (Twitter) | Search scoped to `x.com` / `twitter.com` | Free API tier has no user search. Posts and reserved paths are dropped, keeping `/<handle>` profiles. |
| YouTube | Search scoped to channel/handle URLs | Covers `/@handle`, `/channel/`, `/c/`, `/user/`. The Data API could be added later for more detail. |
| Instagram | Search scoped to `instagram.com` | Graph API only covers owned business accounts, so public search is used. Post and reel paths are dropped. |
| Facebook | Search scoped to `facebook.com` | Graph API needs app review for public data. Vanity, `profile.php` and `/people/` URLs are kept. |
| Threads | Search scoped to `threads.net/@handle` | No public API yet. Post URLs are dropped. |
| WhatsApp | Public click-to-chat links | No profile network exists. Only public `wa.me` / `chat.whatsapp.com` links that owners published are picked up. No messages sent, no groups joined. |
| Email / Phone | Pulled from public pages | Taken from `mailto:` / `tel:` links and page text on the person's own site, then validated. Returned inside `social_link`. |

All nine platform names from the assignment are used as given: Google, LinkedIn,
X, YouTube, Instagram, WhatsApp, Facebook, Email, Threads. There are two extra
labels: `Website` (the person's own site found through Google, kept separate
from a raw Google search URL) and `Phone` (the assignment wants phone numbers in
`social_link` but doesn't give a label, so a `Phone` entry carries a `tel:`
link).

Adding a new platform is just a new subclass in `app/platforms/` added to the
registry.

## How the pipeline works

```
query
  -> understand it (LLM, or rule-based fallback)
  -> search each platform in parallel, failures isolated
  -> merge duplicate profiles
  -> score relevance and filter
  -> pull public contacts from own pages (with SSRF check)
  -> validate with Pydantic and return JSON
```

The platform searches run together with `asyncio.gather`. If one times out, hits
a quota, or errors, it's logged and noted in `platform_notes` and the request
still returns.

## LLM comparison and model choice

The model needs to read the query, generate search terms and classify
relevance, with good JSON output, decent speed and low cost.

Pricing and limits below were gathered in early 2026 and should be checked
against each provider's current pricing page. Speed and accuracy notes are rough
estimates for this workload, not formal benchmarks.

| | Gemini Flash-Lite | GPT-4o-mini | Claude 3.5 Haiku |
|---|---|---|---|
| Input / 1M tokens | ~$0.10 | ~$0.15 | ~$0.80 |
| Output / 1M tokens | ~$0.40 | ~$0.60 | ~$4.00 |
| Context window | ~1,000,000 | ~128,000 | ~200,000 |
| Speed | very fast | fast | fast |
| JSON output | native JSON mode | native json_object mode | prompted JSON |
| Free tier | yes | no | no |

I went with Gemini Flash-Lite (set as `gemini-flash-lite-latest`, so it tracks
the current version instead of breaking when an older one is retired). It's the
cheapest option, has a free tier so the demo costs nothing, supports a native
JSON mode, and has a large context window for passing search snippets. The work
here isn't heavy reasoning, so a fast flash-class model is enough.

Keeping cost down:

- Everything that can be plain Python is plain Python: URL filtering, email and
  phone validation, name cleanup and dedup use no tokens.
- Search results are cached within a request to avoid repeat calls.
- The LLM relevance pass only looks at prospects that already have some text
  signal, and trims each one's evidence to about 400 characters.
- One call for understanding and one batched call for relevance, not one call
  per prospect.
- Setting `USE_LLM_RELEVANCE=false` turns the relevance LLM pass off entirely.

Rough numbers per request:

| | |
|---|---|
| Model | Gemini Flash-Lite (`gemini-flash-lite-latest`) |
| Input tokens | ~3,000 to 6,000 |
| Output tokens | ~1,000 to 2,000 |
| LLM cost | under a cent |
| Main cost | Google Search API (free up to 100/day, then ~$5 per 1,000 queries; ~8-11 searches per request) |
| Response time | ~3 to 8 seconds, mostly network |
| Fallback | GPT-4o-mini (`LLM_PROVIDER=openai`) |

## Project layout

```
ai-prospect-discovery/
  app/
    main.py                      FastAPI app, routes, error handling
    config.py                    settings from env vars
    schemas.py                   request/response models
    services/
      query_service.py           query understanding + fallback
      search_service.py          web search client (Google CSE / SerpAPI)
      prospect_service.py        the pipeline
      profile_extractor.py       public contact extraction
      deduplication_service.py   merging duplicate profiles
      relevance_service.py       relevance scoring and filtering
      llm_service.py             Gemini/OpenAI/Anthropic wrapper
    platforms/
      base.py google.py linkedin.py x_platform.py youtube.py
      instagram.py facebook.py threads.py whatsapp.py
    utils/
      validators.py              URL/SSRF, email, phone
      normalizers.py             name and handle cleanup
  tests/
    test_prospect_discovery.py
  .env.example
  .gitignore
  requirements.txt
  README.md
```

## Tests

```bash
pytest -q
```

The tests run offline, no keys or network. They cover email and phone
validation, the SSRF check, name and handle cleanup, per-platform URL filtering,
merging duplicates (including not merging different people), the fallback
parser, relevance scoring, JSON parsing from the model, and the API itself,
including that a request with no keys returns zero prospects rather than fake
ones.

## Deployment

It's a standard ASGI app. `render.yaml` is included, so on Render you can use
New > Blueprint, point it at this repo, and it picks up the build/start
commands and env vars on its own. A `Procfile` is there too for Railway or
Heroku.

To wire it up by hand on any host:

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Set `GEMINI_API_KEY`, `SEARCH_PROVIDER`, and the matching search keys
  (`SERPAPI_API_KEY`, or `GOOGLE_SEARCH_API_KEY` + `GOOGLE_SEARCH_CX`) as
  environment variables, plus `LLM_PROVIDER` if not Gemini. Don't commit them.

The two keys in `render.yaml` are marked `sync: false`, so Render asks for them
in the dashboard instead of reading them from the repo.

## Notes on safety

- No made-up data. Names, links, emails and phones are only returned when a real
  source has them.
- Public data only, no login or gated pages.
- SSRF check on every outbound page fetch: only http/https, and hostnames that
  resolve to private, loopback, link-local or reserved IPs (localhost,
  127.0.0.1, 10.x, 192.168.x, 169.254.x and so on) are blocked.
- `.env` is git-ignored, only `.env.example` is committed.
- Emails are regex-checked with a noise-domain filter, phones validated with
  libphonenumber and returned in E.164.
- Missing keys, quota limits, timeouts and single-platform failures produce
  warnings, not crashes.
