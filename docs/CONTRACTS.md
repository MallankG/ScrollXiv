# Contracts between the parts

Each folder is built and tested on its own. This file is what they agree on. Change it first, then the code.

| Folder | Language | Job |
|---|---|---|
| `worker/` | TypeScript, Hono, Cloudflare Worker + D1 + R2 | API, media, feeds, also serves `web/dist` |
| `web/` | React, Vite, TypeScript | The app and the in-browser recommender |
| `daily/` | Python 3.12 | Collects papers, embeds, finds similar ones, sends them to the worker |
| `generator/` | Python 3.12 | Paper to video. `schema.py` holds the storyboard format |
| `shared/topics.json` | data | The list of topics, used by all parts |

The database is `worker/migrations/0001_init.sql`.

## Rules

- JSON everywhere. Errors are `{"error":{"code":"not_found","message":"..."}}` with a matching HTTP status.
- Dates are ISO 8601 UTC text. Paper ids have no version (`1706.03762`, old style `hep-th/9901001`).
- Lists return `{"items":[...],"next_cursor":string|null}`. Cursors are opaque.
- `device` is a random UUID made by the browser. The worker stores only a salted hash of it.
- Free Cloudflare limits are design limits: 10 ms CPU and 50 database queries per request, 100k requests and 100k rows written a day. Write many rows with one statement using `json_each(?)`.

## Types

```ts
type Video = { id:string; url:string; thumbnail:string; captions:string; title:string; takeaway:string;
               duration:number; width:number; height:number; published_at:string }   // urls look like /media/<key>
type Paper = { id:string; title:string; authors:string[]; summary:string; topics:string[]; code_url:string|null;
               published_at:string; votes:number; comments:number; stars:number; stars_gained:number;
               likes:number; saves:number; requests:number; hot:number; reason:string|null; video:Video|null }
type PaperDetail = Paper & { abstract:string; license:string|null; arxiv_url:string;
               timeline:TimelineEntry[]; similar:Paper[] }
type TimelineEntry = { beat:string; scene:string; start:number; end:number; say:string;
               sources:{id:string; section:string; text:string}[] }                  // text cut to 300 characters
type Candidate = Paper & { embedding:string|null; quality:number }                   // base64 int8 x 384
```

`reason` is a short sentence such as "120 votes, 900 new stars this week".

## Public API

| Route | Notes |
|---|---|
| `GET /api/health` | `{ok:true, papers, videos}` |
| `GET /api/topics` | contents of `shared/topics.json`, id and label only |
| `GET /api/feed/new?tab=today\|week\|rising&topic=&cursor=` | Today = last 48 hours. Rising orders by attention gained over 7 days |
| `GET /api/feed/videos?topic=&cursor=` | Every published video in the database, newest first |
| `GET /api/feed/candidates` | `{generated_at, dim:384, items:Candidate[]}`, up to 300, all recent published videos first. Rebuilt when older than 10 minutes, stored in R2 |
| `GET /api/search?q=&topic=&has_video=1&has_code=1&since=YYYY-MM-DD&sort=best\|new\|popular&cursor=` | plus `"source":"id"\|"index"\|"huggingface"` |
| `GET /api/suggest?q=` | `{items:[{id,title}]}`, up to 8 |
| `GET /api/papers?ids=a,b,c` | up to 50, for the Saved page |
| `GET /api/papers/:id` | `PaperDetail`. Unknown ids are looked up on Hugging Face and added |
| `POST /api/papers/:id/react` | `{device, kind:"like"\|"save"\|"request", on:boolean}` returns `{likes,saves,requests}` |
| `POST /api/papers/:id/report` | `{reason, details}` |
| `POST /api/events` | `{device, events:[{paper_id,kind,seconds?}]}`, max 50 |
| `GET /media/:key` | supports Range and ETag, `Cache-Control: public, max-age=31536000, immutable` |
| `GET /abs/:id` | the app's `index.html` with title and preview-image tags filled in |

## Admin API: `Authorization: Bearer $ADMIN_TOKEN`

| Route | Notes |
|---|---|
| `GET /api/admin/review` | videos with status `needs_review`, including storyboard, timeline and scenes |
| `POST /api/admin/videos/:id/approve` | publishes it; an older published video of the same paper becomes `replaced` |
| `POST /api/admin/videos/:id/reject` | `{note}` |
| `POST /api/admin/videos/:id/scenes/:scene/redo` | `{note}`, creates a `redo_scene` job with payload `{video_id, scene, note, storyboard}` |
| `GET /api/admin/queue` · `POST /api/admin/queue` | list jobs · `{paper_id}` adds one at top priority |
| `GET /api/admin/reports` · `POST /api/admin/reports/:id/resolve` | |

## Machine API: `Authorization: Bearer $WORKER_TOKEN`

| Route | Notes |
|---|---|
| `POST /api/worker/papers` | `{papers:[PaperIn]}`, max 50. Insert or update. Never erases a field that is sent as null or left out |
| `POST /api/worker/refresh` | recompute `stars_gained` and `hot`, total up events, queue the most wanted papers, clean old rows, drop the cached candidates. Also runs hourly from a cron trigger |
| `POST /api/worker/jobs/claim` | `{worker, lease_seconds}` returns `{job}` or `{job:null}`. Expired leases can be claimed again. Fails for good after 3 attempts |
| `POST /api/worker/jobs/:id/heartbeat` · `/fail` | `{worker, lease_seconds}` · `{worker, error, retry_at?, permanent?}`. With `retry_at` (model limits) the attempt is not counted. With `permanent` (a person must look) it is not tried again |
| `PUT /api/worker/media/:key` | raw body, needs `Content-Length`. Key: `<sha256 first 32>.(mp4\|jpg\|vtt)`. Refuses with 507 when storage would pass `MAX_STORAGE_BYTES` (8 GB) after evicting the least-watched published videos of papers older than 30 days |
| `POST /api/worker/videos` | `VideoIn`. Stores the video in the database as `needs_review` (or `published` when `AUTO_PUBLISH=true`) and finishes the job |

```ts
type PaperIn = { id:string; version?:number; title:string; authors:string[]; abstract:string; summary?:string; topics?:string[];
                 license?:string; code_url?:string; published_at:string; featured_at?:string; embedding?:string;
                 votes?:number; comments?:number; stars?:number; similar?:[string, number][] }
type VideoIn = { job_id?:string; worker?:string; paper_id:string; title:string; takeaway:string;
                 video_key:string; thumbnail_key:string; captions_key:string; duration:number; width:number; height:number;
                 storyboard:object; timeline:TimelineEntry[]; scenes:object[]; model:string; prompt_version:string }
```

## Details worth knowing

- `/api/topics` returns `{items:[{id,label}],next_cursor}`.
- Review items are `Video` plus `paper_id, paper_title, status, storyboard, timeline, scenes, model, prompt_version, review_note, created_at`, at most 20.
- A claimed job is `{id, kind, paper_id, payload, priority, attempts, locked_until, created_at}`.
- Lists carry the first 10 authors, the paper page up to 100.
- Rejecting a published video takes it down. Its files are deleted by a refresh a day later. Its database row stays.
- One open redo per paper, otherwise 409 `already_queued`.
- Posting a video before its files gives 409 `missing_media`. Posting the same video twice returns the first one.
- An unknown paper while Hugging Face is down gives 503 `lookup_failed`. Search still returns our own results.
- Upload limits: mp4 95 MB, jpg 5 MB, vtt 1 MB.
- New Today, Rising and health counts are cached for 10 minutes. Refresh, approve and take-down clear them.
- Early picks and topic mixing apply to Today and This week when no topic filter is set.
- Rate limits per minute: 40 per device, 150 per address, 20 per address for lookups, reports and wrong tokens.
- Pages allow scripts and fonts from our own site only.

## Fresh date

HF features papers days after they reach arXiv. A paper's **fresh date** is the later of `published_at` and `featured_at`. Today, This week, `age_hours` and the recommender's freshness all use it. `Paper` includes `featured_at: string|null`.

Embeddings are `round(127 * unit vector)`, so similarity is the dot product divided by both lengths. Unrelated papers still score about 0.75, so do not show a "similar" paper below 0.80.

`title` is clean text. `abstract` can contain simple LaTeX between dollar signs, which the app should show readably.

## Hot score

```
interest = ln(1+votes) + 0.8*ln(1+stars_gained) + 0.5*ln(1+comments) + ln(1+likes+saves+requests)
hot      = interest / (age_hours + 12)^0.8
```

New Today shows at most 3 papers of one main topic in the first 10, and gives 2 of the first 10 places to papers with no votes that share a topic with the hottest papers ("early pick").

## Recommender (runs in the browser)

Points: save or finish +3, like or open_paper +2, half +1, skip -1, not_interested -4, halving every 14 days. Up to 5 interest groups per viewer.
`score = 0.45*match + 0.20*popularity + 0.15*freshness + 0.10*quality + 0.10*followed topic - rejection penalty`, each part scaled 0 to 1.
Then: no repeats, at most 2 in a row from one topic, every 8th item is a surprise, about every third item is a card while videos last.

## Generator internals

- `schema.py` is the contract. `scrollxiv_gen/render/` owns templates, layout checks, voice, rendering and joining. `scrollxiv_gen/pipeline/` owns fetching, models, fact checks, caching, the worker client and the command line.
- `render/__init__.py` exports:
  - `TEMPLATES: dict[str, TemplateInfo]` where `TemplateInfo` has `name`, `description`, `params_schema` (JSON schema) and `example`
  - `check_scene(scene, spoken=None) -> list[LayoutIssue]`, runs in a separate process, no rendering
  - `fallback_scene(scene) -> Scene`
  - `speak(storyboard, out_dir, voice="kokoro"|"fake") -> list[SpokenBeat]`
  - `render_storyboard(storyboard, spoken, out_dir, passages=None, quality="draft"|"final", sandbox="docker"|"none") -> RenderResult`
  - `grab_frames(result, scene_id, count=3) -> list[path]`
- Frame: 1080 x 1920, 30 fps. Manim units: 8 wide, 14.222 high. Keep clear for app buttons and text: bottom 3.4 units, and the right 1.2 units below the vertical middle. Captions are drawn by the app, not burned in.

## Environment names

Worker: `ADMIN_TOKEN`, `WORKER_TOKEN`, `DEVICE_SALT` (secrets); `AUTO_PUBLISH`, `MAX_STORAGE_BYTES`, `HF_BASE` (vars). Bindings: `DB`, `MEDIA`, `ASSETS`.
Python: `SCROLLXIV_API`, `WORKER_TOKEN`, `HF_TOKEN`, `GEMINI_API_KEY`, `ZAI_API_KEY`.
