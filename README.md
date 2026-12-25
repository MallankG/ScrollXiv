# ScrollXiv

[![Tests](https://github.com/MallankG/ScrollXiv/actions/workflows/ci.yml/badge.svg)](https://github.com/MallankG/ScrollXiv/actions/workflows/ci.yml) [![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Reels for research. Swipe through short, vertical, animated videos that explain arXiv papers.

**Try the demo: https://scrollxiv.vercel.app**

The free demo server sleeps after 15 quiet minutes, so the first visit can take a minute.

![Four phone screens: a video about attention, its sources, New Today and search](docs/images/app.jpg)

- **For You:** a feed that learns what you like. The learning happens on your device, so nobody else sees your history.
- **New Today:** papers worth watching now, ranked by votes, GitHub stars and age, each with the reason it is there.
- **Search:** by title, author, topic or arXiv link.
- **Sources:** open any video and see which passage each sentence came from.
- **Free:** built to run on free plans only.

## Why

Hundreds of AI papers come out every day and nobody can read them all. A good 2-minute animation can tell you whether a paper is worth your evening. But a summary you cannot check is a risk, so ScrollXiv shows its sources.

## How it works

```
GitHub Actions, once a day          Your computer
  collect papers, tag, embed          paper -> script -> fact check -> voice
            |                         -> animation -> layout check -> video
            v                                     |
     Cloudflare Worker  <-------------------------+
       D1: papers, videos, search, jobs
       R2: video files
            |
            v
     Browser: ranks the feed, plays videos, works offline
```

Every video made is stored as a row in the database, and the feeds are built from those rows. You approve each video at `/admin` before it goes live.

| Folder | What is inside |
|---|---|
| `web/` | The app: React, feed, recommender, search, review desk |
| `worker/` | The API: Cloudflare Worker, D1 database, R2 files |
| `daily/` | The daily paper job: Python |
| `generator/` | The video maker: Python, Manim, Kokoro voice |
| `render-image/` | The locked-down Docker image that runs animation code |
| `deploy/` | The demo server for Render |
| `demo/` | 99 finished videos to start with |
| `evals/` | 20 test papers and the scoring sheet |

## Run it on your computer

You need Node 22.18 or newer. No account needed.

```bash
cd web && npm ci && npm run build
```

```bash
cd worker && npm ci && cp .dev.vars.example .dev.vars && npm run dev
```

In a second terminal, add papers and the demo videos:

```bash
cd worker && npm run seed:local
```

```bash
WORKER_TOKEN=dev-worker-token ADMIN_TOKEN=dev-admin-token node scripts/load-demo.ts
```

Open http://localhost:8787. If you build `web/` again, restart `npm run dev` too, or the page stays blank.

## Put it online

There are two free ways. Both run the same code.

| | Cloudflare | Vercel and Render |
|---|---|---|
| Use it for | The real site | A demo to show people |
| App | Worker | Vercel |
| API, database, videos | Worker, D1, R2 | One Render server with local copies of D1 and R2 |
| Likes and new videos | Kept | **Lost at every restart**, because Render's free plan keeps no files |
| Quiet periods | Always ready | Sleeps, then needs up to a minute to wake |
| Papers | Fresh every day | 400 papers from December 2026 and 99 videos. They do not change, so New Today runs empty after a few days |
| Guide | [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md), written for beginners | [docs/DEMO-SITE.md](docs/DEMO-SITE.md) |

## Make videos

See [docs/VIDEOS.md](docs/VIDEOS.md).

## Tests

| Part | Command |
|---|---|
| API | `cd worker && npm test` |
| App | `cd web && npm test && npm run e2e` |
| App and API together | `./scripts/e2e.sh` |
| The demo server | `./scripts/e2e-render.sh` |
| A site that is already online | `cd web && BASE_URL=https://scrollxiv.vercel.app npm run e2e:real` |
| Daily job | `cd daily && uv run pytest` |
| Video maker | `cd generator && uv run pytest` |

## What I learned

- **Split big files from facts about them.** The database holds a row per video and object storage holds the file.
- **Tight limits can improve a design.** With 10 ms of server time per request, ranking moved into the browser. That made it private and instant too.
- **Make the voice first, then the animation.** It is far easier to fit a picture to a sentence than the other way round.
- **Check layouts with maths before drawing.** Comparing boxes finds overlapping text in seconds, without rendering a frame.
- **Measure before you pick a server.** Cloudflare's local tool needed about 700 MB. Calling the engine under it directly needs about 330 MB, which fits a free 512 MB server.
- **Never trust code a model wrote.** It runs with no network, no keys and no way to write files outside its folder.

## More

[Plan](plan.md) · [Contracts between parts](docs/CONTRACTS.md) · [Product](docs/PRODUCT.md) · [Design](docs/DESIGN.md) · [Security](docs/SECURITY.md)

ScrollXiv is not connected to arXiv, alphaXiv or 3Blue1Brown. Videos are AI-generated and may contain mistakes. MIT license.
