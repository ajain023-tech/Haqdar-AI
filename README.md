# Haqdar AI — *Hakk se, apni yojana*

A free, voice-first assistant that tells a citizen which government schemes they qualify for, why, and which
documents to bring, in Hindi, Hinglish, English or nine more Indian languages (Marathi, Bengali, Gujarati, Punjabi,
Odia, Tamil, Telugu, Kannada, Malayalam; detected from the script, and Bengali, Marathi, Tamil, Telugu and
Gujarati also when typed in Latin letters), with an official myScheme / .gov.in link on
every answer.

**What makes it different:** eligibility is decided by **deterministic rules** over structured criteria. The LLM
only explains the result and must cite a retrieved chunk for every claim, so it cannot make up eligibility.

> Unofficial assistant. Final eligibility is decided by the department; apply via the official link.
> **Data: myScheme.gov.in, Govt. of India.**

**Coverage:** every scheme on myScheme.gov.in, central + all 28 states and 8 union territories (5,204 listed,
28 Nov 2026), with eligibility rules from myScheme's own published filters. Loaded on 30 Nov 2026: 5,219 schemes
(including entries that have since left the listing) across all 36 states/UTs, 5,141 with checkable rules, 3,069 with
a benefit amount. Live counts per state:
[`/coverage`](https://haqdar-api.vercel.app/coverage). Everything runs on free tiers.

**Live:** app **https://haqdar-ai-two.vercel.app** · API **https://haqdar-api.vercel.app/health**
(free tiers: answers take ~10–20 s, and the first request after idle is slower while the server wakes up).

---

## After "you are eligible"

Haqdar goes past discovery: it plans, finds the missing document, avoids clashes, looks ahead, and fights for the money.

| Feature | What it does | Where |
| --- | --- | --- |
| **Haqdar Plan** (F15) | dated week-by-week to-do list: documents first (by ₹ unlocked), then applications by deadline, online before offline; PDF, one `.ics` with every deadline, WhatsApp share, read aloud | `/plan`, [backend/features/plan.py](backend/features/plan.py) |
| **Document Unlock Map** (F16) | ~35 canonical documents with English / Hindi / Hinglish aliases; "income certificate → unlocks 6 schemes · ₹38,000/yr" + where to get it (official portals) | Documents tab, [backend/rules/documents.py](backend/rules/documents.py), `python -m ingest.documents` |
| **Benefit Stacking Optimizer** (F17) | conflicts from exclusion text (regex, then batched LLM), exact branch-and-bound up to 25 schemes, greedy beyond; evidence sentence for every clash | [backend/rules/optimizer.py](backend/rules/optimizer.py), `python -m ingest.conflicts` |
| **Future Forecast** (F18) | the profile (and each child) aged +1…+N years: schemes that open / close and when; life events (baby born, turning 60, …) | `/future`, [backend/features/forecast.py](backend/features/forecast.py) |
| **Rejection Decoder** (F19) | SMS / portal status / photo of the letter → plain reason, fix steps, documents, re-apply rule; patterns first, LLM only as fallback | `/rejected`, [backend/features/rejection.py](backend/features/rejection.py) |
| **Escalation ladder + RTI** (F20) | wait → follow-up → CPGRAMS → RTI → appeals with dates; RTI application under Section 6(1), legal facts with sources in [backend/data/rti_rules.json](backend/data/rti_rules.json) | scheme page "Application stuck?", [backend/features/rti.py](backend/features/rti.py) |
| **Scam Shield v2** (F21) | link allowlist, look-alike domains, shorteners, OTP / UPI PIN / fee / Aadhaar-photo red flags (EN / HI), 🟢🟡🔴 verdict, "Warn your family" card, screenshots, WhatsApp auto-check of forwards | `/check`, [backend/features/scam.py](backend/features/scam.py) |
| **Portal windows** (F22) | registration / correction / renewal / eKYC windows from official notices only, home strip, alerts, page-change check | `/windows`, [backend/features/portal_windows.py](backend/features/portal_windows.py), `python -m ingest.portal_windows check` |
| **My Applications** (F23) | private tracker in the browser: status, applied date, money received, still on the table, export / import | `/applications` |
| **Sahayak mode** (F24) | low-literacy, voice-first: one spoken question per screen, picture buttons, reads the top 3 schemes and the first plan step | 🙋 toggle, `/sahayak` |
| **Offline eligibility** (F25) | criteria bundle + TypeScript port of the rule engine (100% parity on 7,020 checks), cached by the service worker | [frontend/lib/engine.ts](frontend/lib/engine.ts), `npm run test:engine` |
| **Unclaimed benefits dashboard** (F26) | per village / SHG from saved batches: screened, eligible-not-applied, ₹ unclaimed, top schemes and documents; groups of 10+ only; PDF village report | `/helper/dashboard`, [backend/features/dashboard.py](backend/features/dashboard.py) |
| **Practice application or referral** (F28) | "Prepare my form": the facts this scheme needs, what is still missing, document checklist and where to take it; refuses when a rule fails, refers when a person must check; never submitted, identity stays in [brackets] | scheme page, [backend/features/application.py](backend/features/application.py) |
| **Read-back check** (F29) | Sahayak mode repeats what it heard and lets the person fix it before any rule runs | `/sahayak` |
| **Demo stories** (F27) | five fictional personas walk result → plan → future → documents → scam → rejection | landing page "Try a story", [frontend/data/demo_personas.json](frontend/data/demo_personas.json) |

Screenshots ([docs/screenshots/](docs/screenshots/), to be added): `landing.png`, `result-clash.png`,
`documents.png`, `plan.png`, `future.png`, `scam-red.png`, `rejected-rti.png`, `sahayak.png`, `dashboard.png`,
`offline.png`.

---

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion["Offline ingestion (daily)"]
        HF[HF myScheme dump / myScheme scraper] --> P[Parse sections<br/>EN + HI]
        P --> H{content_hash<br/>changed?}
        H -- no --> SKIP[skip: no re-embed]
        H -- yes --> C[Section-aware chunking<br/>~500 tokens, overlap]
        C --> E[Embeddings]
        E --> DB[(Postgres<br/>pgvector HNSW + tsvector GIN<br/>schemes / chunks / versions)]
    end

    subgraph Query["Per question"]
        U[User text / voice] --> LANG[Detect language]
        LANG --> PROF[Profile extractor<br/>eligibility fields only]
        PROF --> R{Router}
        R -- find schemes --> RULES[[Rule engine<br/>eligible / maybe / no]]
        RULES --> FU[Follow-up question<br/>for the most useful missing field]
        R -- scheme X --> RES[Resolve scheme name<br/>aliases, HI/Hinglish]
        RULES --> RET
        RES --> RET[Hybrid retrieval<br/>vector + BM25, RRF<br/>+ English rewrite of HI queries]
        RET --> RR[Reranker<br/>bge-reranker-v2-m3]
        RR --> IDK{score ≥ threshold?}
        IDK -- no --> REF["I couldn't find this in official sources"]
        IDK -- yes --> GEN[Answer generator<br/>cited, user's language]
        GEN --> SC{Self-check<br/>claim → chunk}
        SC -- fail --> RET2[Re-retrieve once<br/>then drop unsupported claims]
        SC -- ok --> OUT[Streamed answer + citations<br/>+ scheme cards + documents]
    end
    subgraph After["After 'you are eligible'"]
        RULES --> STACK[[Stacking optimizer<br/>conflict graph, branch-and-bound]]
        RULES --> UNLOCK[Document unlock map]
        STACK --> PLAN[Haqdar Plan<br/>weeks, deadlines, offices]
        UNLOCK --> PLAN
        RULES --> FC[Forecast<br/>age +N years, life events]
        REJ[Rejection decoder] --> ESC[Escalation ladder<br/>CPGRAMS, RTI, appeals]
        WIN[Portal windows] --> ALERT[Alerts job]
    end
    DB --> RULES
    DB --> RET
    DB -. criteria bundle .-> OFF[Offline TS engine<br/>in the browser]
    REDIS[(Redis<br/>answer cache + rate limit)] -.-> GEN
```

| Layer | Pick (free tier) | Where |
| --- | --- | --- |
| API | FastAPI on Render free | [backend/api/main.py](backend/api/main.py), [render.yaml](render.yaml) |
| Database | Postgres + pgvector + full-text (Supabase / Neon) | [db/schema.sql](db/schema.sql), [backend/rag/store.py](backend/rag/store.py) |
| Embeddings | `intfloat/multilingual-e5-small` (384 dims, Hindi + English), free and self-hosted: documents embedded with sentence-transformers, queries in-process with the int8 ONNX copy (cosine 0.997). Gemini `gemini-embedding-001` remains as `EMBED_PROVIDER=gemini` | [backend/providers/embeddings.py](backend/providers/embeddings.py) |
| Reranker | bge-reranker-v2-m3 on a free HF Space; Gemini, then lexical fallback | [reranker_space/](reranker_space/), [backend/providers/reranker.py](backend/providers/reranker.py) |
| LLM | Gemini Flash behind a provider interface | [backend/providers/llm.py](backend/providers/llm.py) |
| Agent | Plain Python state machine | [backend/agent/flow.py](backend/agent/flow.py) |
| Cache + rate limit | Upstash Redis (in-memory fallback) | [backend/core/cache.py](backend/core/cache.py), [backend/core/ratelimit.py](backend/core/ratelimit.py) |
| Tracing | Langfuse (ingestion API, no SDK) | [backend/core/tracing.py](backend/core/tracing.py) |
| Speech | Sarvam AI (voice UX is Person B's lane) | [backend/providers/speech.py](backend/providers/speech.py) |
| CI + keep-warm | GitHub Actions | [.github/workflows/](.github/workflows/) |

Every provider sits behind one interface, so Gemini can be swapped for an open model in config.
With no `GEMINI_API_KEY` the whole pipeline runs **offline** (hash embeddings, lexical reranker, extractive
answers): that is what the tests and CI use.

---

## Quick start

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # add GEMINI_API_KEY for real answers

# Option A: full local stack (Postgres + pgvector, Redis, API)
docker compose up --build -d
docker compose exec api python -m scripts.load_hf_dataset --state "Uttar Pradesh" --limit 250

# Option B: no Docker, in-memory store (dev only; data is lost on restart)
uvicorn backend.api.main:app --reload

pytest -q                                                            # 424 tests (+ Postgres tests, see below)
python -m eval.run_eval --corpus eval/corpus_sample.jsonl            # metrics table
```

Postgres integration tests run when `TEST_DATABASE_URL` points at a pgvector database (CI starts one):

```bash
docker run -d -p 55432:5432 -e POSTGRES_USER=haqdar -e POSTGRES_PASSWORD=haqdar -e POSTGRES_DB=haqdar pgvector/pgvector:pg16
TEST_DATABASE_URL=postgresql://haqdar:haqdar@localhost:55432/haqdar pytest tests/test_pgstore.py
```

### Loading data

`scripts/load_hf_dataset.py` loads the Hugging Face dump `shrijayan/gov_myscheme` (2,153 myScheme pages as PDFs;
2,135 parse cleanly). It keeps central schemes plus one state (UP by default), parses each page into
*details / benefits / eligibility / exclusions / application process / documents / FAQ*, extracts a document list
and bootstrap criteria, then chunks and embeds. Re-running it only re-embeds schemes whose `content_hash` changed;
old copies go to `scheme_versions`.

```bash
python -m scripts.load_hf_dataset --state "Uttar Pradesh" --limit 250 --dump data/hf_up.jsonl
python -m scripts.load_hf_dataset --from-jsonl data/hf_up.jsonl     # re-index a parsed dump
```

**Own scraper (Person B).** [ingest/](ingest/) discovers every scheme from myScheme's public search listing
(the JSON the /search page loads; `data/all_slugs.jsonl`), then fetches each scheme's public JSON (details,
documents, FAQs) over plain HTTP, one request per second, ~3 s per scheme, cached in `data/raw/myscheme/` with
`source_url` and fetch time (`--mode render` keeps the old headless-Chromium path). It backs off on errors and stops
after 5 in a row, keeping what it has (see [docs/day1-decisions.md](docs/day1-decisions.md)).

**Criteria for free.** `--tags` pages through the listing once per facet value (~100 requests) and records the
eligibility filters myScheme itself publishes per scheme: gender, caste, occupation, marital status, rural/urban,
BPL, disability, minority, student, application mode. [ingest/criteria.py](ingest/criteria.py) turns them into
rules (`criteria_from_tags`) with no LLM call; the text fills income and land limits
([ingest/criteria_batch.py](ingest/criteria_batch.py): 5 schemes per LLM call, resumable).

```bash
python -m ingest.scraper --list-only              # every scheme -> data/all_slugs.jsonl, counts per state
python -m ingest.scraper --tags                   # official eligibility tags -> data/scheme_tags.json
python -m ingest.scraper --discover               # fetch every scheme's JSON -> data/raw/myscheme/ (~4.5 h)
EMBED_PROVIDER=e5 python -m ingest.refresh --offline   # parse + criteria + free e5 embeddings -> database
python -m ingest.criteria_batch --max-calls 200   # income / land limits + benefit amounts, 5 schemes per call
python -m ingest.refresh                          # full job: diff, re-extract changed, inactive/stale, change log
python -m ingest.verify apply-drafts              # load hand-drafted criteria (ingest/criteria_drafts.json)
python -m ingest.verify export --top 50           # checklist for hand verification against guideline PDFs
python -m ingest.verify import verification/checklist.csv
python -m ingest.verify cross-check --top 50      # flag page vs guideline-PDF disagreements (needs Gemini)
```

The refresh runs nightly in [daily-refresh.yml](.github/workflows/daily-refresh.yml) (needs the `DATABASE_URL`
and `GEMINI_API_KEY` secrets). Scheme status: **verified** = checked by hand against the guideline PDF;
**auto** = extracted, not reviewed; **stale** = not re-checked for 30+ days, or changed after verification.

`eval/corpus_sample.jsonl` is a committed 215-scheme sample (the 20 gold schemes, 150 other central schemes,
45 UP schemes) so CI and the eval run without network access.

---

## API contract (frozen Day 1)

| Method | Path | Returns |
| --- | --- | --- |
| POST | `/chat` | SSE stream (or JSON with `"stream": false`): answer, citations, scheme cards, follow-up question |
| POST | `/voice` | multipart `audio` (+ optional edited `transcript`) → transcript + same as `/chat` + `audio_url`; `transcribe_only=true` → transcript only (for editing), `speak_only=true` → `audio_url` for `transcript` |
| POST | `/eligibility` | profile → schemes in "apply for this first" order with eligible / maybe / no + reasons + `checks` (every rule as ok / fail / unknown), `top` (Top 3 to apply for now: money you get, deadline, effort), the smart next question (`follow_up` with `settles`: how many "maybe" schemes one answer decides), `benefit_monthly`, `documents_canonical` |
| POST | `/why` | `{slug, profile, lang}` → "Why this result": each rule as ok / fail / unknown next to the official eligibility sentence it comes from |
| POST | `/search` | retrieval only: `{query, state?, category?, mode: vector\|hybrid\|rerank, k}` |
| GET | `/schemes/{slug}` | scheme detail, documents, source, last checked, verification |
| GET | `/schemes/{slug}/reminder.ics?days_before=3&lang=en` | `text/calendar`: an all-day reminder N days before the published deadline (404 when there is none) |
| GET | `/offices?state=&district=&lat=&lng=&type=` | `[{name, type, address, district, lat, lng, distance_km?}]`: tehsil / taluka offices (certificates) and block development offices (applications); nearest first with lat/lng, else by name in the district. Data: LGD, Ministry of Panchayati Raj, data.gov.in (GODL-India), loaded by `python -m scripts.load_offices` |
| GET | `/updates` | recent change log ("3 updated, 1 new") |
| POST | `/admin/ingest` | trigger a load / re-crawl (`X-Admin-Token`); `GET` shows the last run |
| POST | `/check` | fake-scheme checker: `{"text", "lang"}` -> `verdict` (official / similar / not_found), `matches[]`, `red_flags[]`, `advice` |
| GET | `/coverage` | schemes per state: loaded, with checkable rules, verified, stale, with a benefit amount |
| POST | `/household` | one family: `shared` facts (state, income, BPL, …) + `members[]` (age, gender, work, …) -> schemes per person + family total |
| POST | `/eligibility/batch` | helper mode for CSC / NGO workers: up to 100 profiles (`ref` = row number, never a name) |
| POST | `/batches` | saved helper batch: `{rows: [{ref, group?, profile, applied?, documents?}], label}` → `{id, totals}` (₹ and counts overall and per group; rows keep the worker's reference only, never a name; deleted after 30 days) |
| GET | `/batches/{id}` | results per beneficiary + totals |
| GET | `/batches/{id}/pdf` | one A4 page per beneficiary: eligible schemes, amounts, documents, deadline, official link as a QR code (English: the PDF uses the built-in Helvetica, which has no Indian scripts) |
| POST | `/grievance` | `{slug, issue: rejected / delayed / not_paid / other, details?, lang}` -> common reasons + a CPGRAMS-ready letter |
| POST | `/documents/check` | multipart `image` (JPEG / PNG / PDF, ≤ 5 MB), `slug`, `doc_name`, `lang` → `{ok, doc_type, issue_date?, expiry_date?, problems[{code, message}], advice}`: wrong type, expired, income certificate older than 12 months, unreadable, not on the scheme's list. The image is read by Gemini Vision in memory and never written to disk, database, cache, logs or traces |
| POST | `/alerts/subscribe` | `{channel: whatsapp \| push, endpoint, profile, lang}` → `{id}`. Push: the browser's PushSubscription JSON. WhatsApp: the number, stored only as an HMAC |
| DELETE | `/alerts/{id}` | unsubscribe → 204 |
| GET | `/alerts/config` | `{push, vapid_public_key, whatsapp}`: what the frontend can offer |
| GET/POST | `/whatsapp/webhook` | WhatsApp Cloud API bot (text + voice notes); inert until the `WHATSAPP_*` variables are set |
| POST | `/feedback` | `{slug, verdict_shown, reason, profile}` → `{id}`: "this verdict was wrong". Profile = eligibility fields only; phone / Aadhaar-like numbers and e-mails are removed from `reason` |
| GET | `/admin/review` | `X-Admin-Token`: hand-drafted criteria not yet verified, verified schemes changed since, and user feedback by scheme (most-reported first) |
| POST | `/admin/review/{slug}` | `X-Admin-Token`, `{action: approve \| edit \| reject, criteria?}`: approve / save corrected criteria → `verified`; reject → back to myScheme's published tags only, `auto` |
| GET | `/documents/types?lang=` | canonical documents for the "I have these" checklist (F16) |
| POST | `/documents/unlock` | `{profile, have_documents, lang}` → missing documents ranked by ₹ and schemes unlocked, where to get each (official source) |
| POST | `/stacking` | `{profile, lang}` → schemes that clash, the best non-clashing set, the evidence sentence for each clash (F17) |
| POST | `/plan` | `{profile, have_documents, lang, district?, start?}` → weeks of dated steps, summary (₹/year, steps, office visits) (F15); `/plan/pdf`, `/plan/ics` for the PDF and one calendar file |
| POST | `/forecast` | `{profile, members?, years, event?, lang}` → schemes that open / close per year and per member, life-event diff (F18) |
| POST | `/rejection/decode` | `{text, slug?, lang}` → reason, fix steps, documents, `can_reapply` (only from the scheme text); `/rejection/decode/image` multipart photo, read in memory (F19) |
| POST | `/rti` | `{slug, application_date?, lang}` → RTI application (Section 6(1)) with [bracketed] personal fields and fee note; `/rti/pdf` (F20) |
| POST | `/application/draft` | `{slug, profile, have_documents, lang}` → `route` (ready / gaps / refer / refused), practice draft, missing questions, documents, referral, `spoken`; `/application/draft/pdf` (F28) |
| GET | `/escalation?slug=&applied_on=&rti_filed_on=` | ladder steps with `available_from` dates and legal basis (F20); the first and second appeal count from the RTI filing date (Section 19(1)), so without `rti_filed_on` they say "30 days after you file your RTI" |
| POST | `/check/image` | multipart screenshot (read in memory) → same as `/check`; `/check` now also returns `level` (green / yellow / red), `urls[]`, `flags[]`, `share_text` (F21) |
| GET | `/portal-windows?state=&slugs=` | windows: open / opens_soon / upcoming / closed / not_announced, from official notices (F22) |
| GET | `/criteria/export?state=` | gzip criteria bundle (central + that state) for the offline rule engine (F25) |
| POST | `/batches/dashboard` | `{ids}` → per-group unclaimed benefits, groups of 10+ only; `/batches/dashboard/pdf` village report (F26) |
| GET | `/health` | liveness + DB check, used by the keep-warm ping |
| GET | `/metrics` | LLM / embedding usage counters and estimated cost per 1,000 queries |

**`POST /chat`** request: `{"message": "...", "session_id": "<uuid>?", "lang": "auto|en|hi|hinglish", "profile": {...}?, "stream": true}`

SSE events, in order:

| Event | Payload |
| --- | --- |
| `meta` | `session_id`, `lang`, `intent` (`find_schemes` / `scheme_question`), `profile`, `trace_id` |
| `cards` | `schemes[]`: the rule engine's matches, sent before retrieval and the LLM so they show at once |
| `token` | `text`: the next piece of the answer as the LLM writes it |
| `revise` | `text`: the self-check changed the answer, replace what was streamed |
| `final` | `answer {text, lang, citations[], refused, disclaimer}`, `schemes[]` (cards), `follow_up {field, question, affects, options?}`, `self_check`, `retrieval`, `timings_ms`, `cached` |
| `error` | `detail` |

Scheme card: `slug, name, state, category, verdict, reasons[], missing[], also_check[], benefits, benefit_amount, apply_mode[], documents_required[], source_url, last_checked, verification`.

`/eligibility` also returns `money {eligible_total, eligible_schemes, maybe_total, maybe_schemes}` (yearly ₹ from
each scheme's benefit text, an estimate) and, for each ruled-out scheme, `nearest`: the closest scheme in the same
category the user does qualify for. `/schemes/{slug}` adds `apply_steps[]` (online / offline, numbered),
`evidence` (the official eligibility sentence behind each rule), `apply_mode[]` and `deadline` (ISO date or null).

Citation: `n, slug, name, section, source_url, last_checked, verification, snippet`.

Profile fields (the only personal data accepted, stored or sent to the LLM): `state, age, gender, occupation,
annual_income, land_acres, social_category, disability, bpl, marital_status, residence, minority, education,
pregnant, children, girl_children, ration_card, ex_serviceman` (all optional; `education` = none | primary | secondary |
higher_secondary | graduate | postgraduate, `ration_card` = AAY | PHH | NPHH | none). Names, phone numbers and Aadhaar
are dropped.

---

## Evaluation

The same 100 questions (40 Hindi, 30 Hinglish, 30 English; about a third describe a need without naming the
scheme) plus 10 trick questions about schemes that don't exist run through four setups:
[eval/build_questions.py](eval/build_questions.py), [eval/run_eval.py](eval/run_eval.py).

**Automatic accuracy tests** ([eval/accuracy.py](eval/accuracy.py), [eval/accuracy/people.json](eval/accuracy/people.json)):
51 sample people (the five demo stories and their variations, plus traps such as a farm labourer and a postdoctoral
fellowship) × the schemes they should and shouldn't get, 169 checks, each with the official rule behind it. Result
on 28 Dec 2026: **169/169 (100%)** on the committed offline sample; it runs in CI (`tests/test_accuracy.py`), so a
wrong match fails the build. `python -m eval.accuracy --live` runs the same people against the live database.

**Offline run** (hash embeddings, lexical reranker, extractive answers; 215-scheme corpus with the drafted criteria
for the 44 hand-drafted schemes; 28 Dec 2026):

| Setup | Recall@5 | Faithfulness | Eligibility accuracy | Refusal (trick) | False refusals | p95 latency (s) |
| --- | --- | --- | --- | --- | --- | --- |
| Vector only | 85% | — | — | 10/10 | 0 | 0.08 |
| + BM25 hybrid | 95% | — | — | 10/10 | 0 | 0.09 |
| + Reranker | 96% | — | — | 10/10 | 0 | 0.09 |
| + Rule engine + self-check | 95% | — | 100% (61/61) | 10/10 | 0 | 0.09 |

Read these as a pipeline regression check, not the headline numbers: offline answers are extractive, so
faithfulness is trivially 100% and is left out, and latency excludes every network call. Recall by language for
the last row: Hindi 93%, Hinglish 97%, English 97%.

Eligibility accuracy compares rule-engine verdicts with hand labels for 10 personas × their candidate schemes
([eval/profiles.json](eval/profiles.json), labels taken from each scheme's official rules). With only the regex
bootstrap criteria it is 46%; with the drafted criteria it is 100%. Conditions the criteria fields can't hold are
read from each scheme's name and official condition lines ([backend/rules/special.py](backend/rules/special.py)):
researcher / PhD, tea or plantation worker, registered construction worker (labour card), a death in the family, a
marriage coming up, pregnancy, daughters, class 10 passed, a state named in the text, organisations and community works
(never a personal benefit) and narrow groups (patients, awards: at best "maybe"). Unknown → "maybe" and the follow-up
asks; known and wrong → "no". The offline browser engine gets the same checks precomputed in its bundle (100% parity).

**Live run** (Gemini embeddings + flash-lite + Gemini reranking, Supabase): run once every chunk has a vector
(`python -m scripts.backfill_embeddings` reports what's left). Within the free tier, use the economical mode:

```bash
LLM_WAIT_ON_LIMIT=1 python -m eval.run_eval --retrieval-only 1,2,3 --answer-sample 30
```

Setups 1–3 measure recall@5 only; setup 4 answers 30 questions (stratified 12/9/9 by language) plus the 10 trick
questions.

**Gemini run** (15 Dec 2026): the full live database (5,266 schemes, all states), free e5 embeddings,
Gemini flash-lite for query rewriting, reranking, answers, self-check and the faithfulness judge,
`LLM_WAIT_ON_LIMIT=1`, run from a laptop against Supabase:

| Setup | Recall@5 | Faithfulness | Eligibility accuracy | Refusal (trick) | False refusals | p95 latency (s) |
| --- | --- | --- | --- | --- | --- | --- |
| Vector only | 83% | — | — | — | — | 9.0 |
| + BM25 hybrid | 82% | — | — | — | — | 17.1 |
| + Reranker | 86% | — | — | — | — | 21.5 |
| + Rule engine + self-check | 85% | 100% | 54% (33/61) | 10/10 | 3/30 | 30.4 |

Recall by language for the last row: Hindi 88%, Hinglish 83%, English 83%. How to read it:

- **Recall** is ~10 points under the offline run because the haystack is 25× bigger (5,266 schemes instead of
  215), and many state schemes share names with central ones. The reranker adds 3–4 points.
- **Eligibility accuracy 54%** (this 15 Dec run, 61 checks) is out of date. The current number comes from the
  50-person accuracy test (`python -m eval.accuracy --live --save frontend/data/accuracy.json`), which is what
  /impact shows: **83.1% (138/166 checks, 51 people) on the live database, 1 Jan 2027**. Most misses are
  "maybe" where the official answer is "eligible", because hand-drafted criteria are not yet applied to the live
  database (`python -m ingest.verify apply-drafts`).
- **Latency** includes free-tier waits: with `LLM_WAIT_ON_LIMIT=1` a rate-limited call sleeps until Gemini accepts
  it, so p95 measures the quota more than the pipeline. 20 of the reranker's replies were malformed in this run;
  the parser now accepts the other shapes Gemini returns.
- `ssy` (Sukanya Samriddhi) is missing from the live database, so one gold scheme can't be found.

Fixes made from the first offline run ("fix the worst failures"):

1. **Hindi questions could not reach English chunks** (Hindi recall 50%). Added cross-lingual query rewriting
   ([backend/rag/query.py](backend/rag/query.py)): each Hindi/Hinglish question is also searched as an English
   query (Gemini rewrite; welfare glossary offline) and both lists are fused with RRF. Hindi recall 55% → 95%
   (setup 4).
2. **"6000 रुपये किस योजना" was read as a scheme name** and refused. The name detector now stops at the first
   generic word ("किस", "wali", "koi"). Separately, a slightly negative cosine score triggered a refusal even
   with the threshold off. False refusals 19 → 0.
3. **"Digital Gaay Bima Yojana" matched real "… Bima Yojana" schemes.** A named scheme now needs ≥ 60% of its
   distinctive words in one hit's name. Trick refusals 8/10 → 10/10.
4. **Rules cut retrieval to an arbitrary top 15** when the profile was thin, which made setup 4 worse than setup 3.
   Rules now only exclude schemes that are definitely "no".
5. **Schemes with no extracted criteria showed as "eligible".** They are now "maybe" until criteria exist.

**Per-state check** ([eval/state_eval.py](eval/state_eval.py)): for every state, sample loaded schemes and search
with myScheme's one-line description (the scheme's own name words removed), filtered to that state; a hit is the
scheme in the top 5. A known-item regression check that search works across India, not a hand-labelled eval:
`EMBED_PROVIDER=e5 python -m eval.state_eval --per-state 10`.
Result on 30 Nov 2026 (full load, 10 per state): **75.6% recall@5 over 369 schemes in 37 groups**. Range: 100% in
Arunachal Pradesh, Karnataka and Sikkim; 40–50% in Mizoram, Bihar, Rajasthan, Jammu And Kashmir and central schemes,
where many schemes share near-identical one-line descriptions (e.g. several scholarships of one department).

Load test (Day 6): `locust -f loadtest/locustfile.py --host <api> --users 50 --spawn-rate 5 --run-time 5m --headless --csv loadtest/results`,
then `python -m loadtest.report --api <api>` prints p50/p95/p99 per endpoint and cost per 1,000 queries from
`/metrics`.

**Load test on the live API** (16 Dec 2026; 50 users, 5 minutes, one laptop in India → Vercel `bom1` → Supabase;
no `/chat`, hybrid search, so no Gemini quota was used; times in ms, failures include 429s):

| Endpoint | Requests | Failures | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- |
| POST /eligibility | 469 | 368 (347 × 429, 21 × 500) | 510 | 14,000 | 31,000 |
| POST /search (hybrid) | 240 | 199 (185 × 429, 14 × 500) | 510 | 31,000 | 35,000 |
| GET /schemes/{slug} | 357 | 41 | 1,400 | 30,000 | 31,000 |
| GET /schemes/{slug}/reminder.ics | 140 | 13 | 1,400 | 30,000 | 30,000 |
| GET /offices | 211 | 2 | 540 | 870 | 11,000 |
| POST /check | 118 | 16 | 6,000 | 34,000 | 58,000 |
| GET /coverage | 123 | 12 | 290 | 30,000 | 30,000 |
| GET /health | 128 | 0 | 1,400 | 30,000 | 31,000 |
| All | 1,786 | 651 | 970 | 30,000 | 32,000 |

What it shows: the **median** request is under 1.5 s, but the tail sits at 30 s. That is the database pool timeout:
every Vercel instance opens its own connections and Supabase's **session** pooler (port 5432) caps them, so under
load requests queue for 30 s and 119 failed with `PoolTimeout`. The fix is Supabase's **transaction** pooler
(port 6543), which the store now supports (prepared statements are switched off automatically for `:6543` or
`DB_TRANSACTION_POOLER=1`; checked against Supabase). The 532 × 429 are the per-IP limiter doing its job: all 50
simulated users share one IP, and `/eligibility` + `/search` allow 30 POSTs per IP per minute.

**Cost per 1,000 queries**: ₹0 on the free tiers. At paid Gemini prices (the placeholders in
[backend/core/usage.py](backend/core/usage.py): $0.30 / $2.50 per 1M input / output tokens), the Gemini eval's
410 queries (100 questions × 3 retrieval setups + 40 full answers with rewrite, rerank, answer, self-check and
judge) used 349 LLM calls, 451,647 input and 15,233 output tokens: **$0.43 per 1,000 queries**, about ₹36. Embeddings
cost nothing (self-hosted e5). A full chat answer is most of that; retrieval-only calls are cheaper.

---

## Alerts

`python -m backend.features.alerts` runs after the nightly refresh ([daily-refresh.yml](.github/workflows/daily-refresh.yml)).
For each subscriber the **rule engine** checks the saved profile against schemes added or changed in the last
26 hours (eligible only) and schemes whose close date is 3 days away (eligible or maybe). At most one message per
subscriber per day; expired push subscriptions are deleted. Web push needs `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`
and `VAPID_SUBJECT` (generate with `vapid --gen`) on the API and as GitHub secrets; without them push alerts are
skipped. WhatsApp numbers are never stored, so WhatsApp alerts wait in the subscription and are sent the next time
that person messages the bot (also the only time Meta allows a free-form message); on WhatsApp, "alerts on" /
"alerts off" subscribe with the chat's profile or stop.

## WhatsApp bot

The same agent answers on WhatsApp (text and voice notes; replies carry the answer, sources, up to 3 scheme
cards and the follow-up question). Phone numbers are never stored: each chat's session id is an HMAC of the
number. Setup (Meta's free tier):

1. Create an app at developers.facebook.com → add **WhatsApp** → note the test **Phone number ID** and a
   **permanent access token** (System user in Business settings).
2. Set on the API (Vercel): `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_APP_SECRET` (App settings → Basic)
   and `WHATSAPP_VERIFY_TOKEN` (any random string), then redeploy.
3. In WhatsApp → Configuration, set the callback URL to `https://haqdar-api.vercel.app/whatsapp/webhook`, the
   same verify token, and subscribe to **messages**.

## Deploy

The live setup is two Vercel projects (API + frontend) on free tiers:

| Piece | Where | Notes |
| --- | --- | --- |
| Database | Supabase (Postgres 17 + pgvector), **Transaction pooler** URL (port **6543**) | recommended for the serverless API: each Vercel instance opens its own connections, and the session pooler (5432) caps them, which caused the 30 s `PoolTimeout` tail in the load test. [backend/rag/store.py](backend/rag/store.py) turns prepared statements off automatically for `:6543` (or `DB_TRANSACTION_POOLER=1`). Use the session pooler (5432) only for long jobs that need session state; the direct `db.<ref>.supabase.co` host is IPv6-only |
| Cache + rate limit | Upstash Redis via its REST API (`UPSTASH_REDIS_REST_URL` / `_TOKEN`) | `REDIS_URL` also works |
| LLM | Gemini `gemini-3.5-flash-lite` for everything, `gemini-3.1-flash-lite` as fallback | measured free tier (27 Nov 2026): flash-lite 15 requests/min; `gemini-3.5-flash` only 5/min and **20/day**, so it isn't used |
| Embeddings | `multilingual-e5-small` (`EMBED_PROVIDER=e5`, `E5_BACKEND=onnx` on the API) | free: no quota. Documents are embedded on the nightly runner (or locally); the API embeds queries in-process (~10 ms; the 118 MB model downloads at cold start, so keep-warm also sends one search). Gemini embeddings (1,000 texts/day free) remain as a fallback provider |
| Reranker | Gemini (flash-lite) scores the top 20 | the bge Space needs Hugging Face PRO for Docker; `reranker_space/` is ready if you upgrade |
| API | Vercel Python function ([api/index.py](api/index.py), [vercel.json](vercel.json)) | `render.yaml` + `Dockerfile` remain for Render/Docker hosting |
| Frontend | Vercel, root directory `frontend` | `NEXT_PUBLIC_API_URL` = the API URL |
| Tracing | Langfuse cloud | |

Steps:

1. **Database:** `python -c "from backend.rag.store import PgStore; from backend.core.config import get_settings; PgStore.init_schema(get_settings().database_url)"`
2. **Data:** `python -m scripts.load_hf_dataset --from-jsonl eval/corpus_sample.jsonl --state any`, then
   `python -m ingest.refresh --offline` (scraped pages) and `python -m ingest.verify apply-drafts`.
3. **API:** pushing to `main` deploys project `haqdar-api` (repo root; or `vercel deploy --prod` there), with the variables from `.env`
   (`DATABASE_URL`, `UPSTASH_*`, `GEMINI_API_KEY`, `LLM_*`, `LANGFUSE_*`, `SARVAM_API_KEY`, `ADMIN_TOKEN`,
   `RERANK_PROVIDER=llm`, `DB_POOL_MAX=2`, `CORS_ORIGINS`).
4. **Frontend:** pushing to `main` deploys project `haqdar-ai` (Vercel root directory `frontend`) with `NEXT_PUBLIC_API_URL`.
5. **GitHub:** secrets `DATABASE_URL`, `GEMINI_API_KEY` (nightly refresh) and variable `API_URL` (keep-warm ping).

Check the free-tier limits on the day (Gemini quotas changed during the build) and use `/metrics` as the usage log.

---

## Repo layout and ownership

| Path | Owner | What |
| --- | --- | --- |
| `backend/rag/` | Person A | chunking, store (Postgres + in-memory), hybrid search + RRF, rerank, query rewrite, answers, self-check, indexer |
| `backend/agent/` | Person A | router, scheme resolver, state machine |
| `backend/api/` | Person A | FastAPI app and schemas |
| `backend/core/`, `backend/providers/` | Person A | config, cache, rate limit, tracing, usage; LLM, embeddings, reranker, speech interfaces |
| `eval/`, `loadtest/` | Person A | question set, four-setup eval, Locust |
| `scripts/load_hf_dataset.py` | Person A | Day 1 bootstrap corpus |
| `backend/rules/` | Person B | rule engine (reasons in en/hi/hinglish, `also_check`), profile extractor (understands short follow-up replies), follow-up picker (asks for the field that resolves the most results) |
| `ingest/` | Person B | myScheme scraper, parser, criteria extraction, daily refresh, verification workflow, drafted criteria |
| `frontend/` | Person B | Next.js installable web app: chat, cards, voice, checklist, updates panel, share link |
| `eval/profiles.json` | Person B | 10 personas with hand labels |
| `docs/` | Person B | demo script, pitch deck content, Day 1 decisions and the tasks only a person can do |

---

## Data credit and privacy

Scheme data: **myScheme.gov.in, Govt. of India**, via the community dataset
[shrijayan/gov_myscheme](https://huggingface.co/datasets/shrijayan/gov_myscheme) (Apache-2.0) and the own scraper; the HF data fills the gaps until the scraper has
re-crawled everything. Only eligibility fields reach the LLM or the session store. The source allowlist is `myscheme.gov.in`,
`*.gov.in`, `*.nic.in`.
