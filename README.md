# ScrollXiv

Reels for research. Swipe through short, vertical, animated videos that explain arXiv papers.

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
| `demo/` | Three finished videos to start with |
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

New to Cloudflare? [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md) explains the ideas and every step.

## Make videos

See [docs/VIDEOS.md](docs/VIDEOS.md).

## Tests

| Part | Command |
|---|---|
| API | `cd worker && npm test` |
| App | `cd web && npm test && npm run e2e` |
| App and API together | `./scripts/e2e.sh` |
| Daily job | `cd daily && uv run pytest` |
| Video maker | `cd generator && uv run pytest` |

## What I learned

- **Split big files from facts about them.** The database holds a row per video and object storage holds the file.
- **Tight limits can improve a design.** With 10 ms of server time per request, ranking moved into the browser. That made it private and instant too.
- **Make the voice first, then the animation.** It is far easier to fit a picture to a sentence than the other way round.
- **Check layouts with maths before drawing.** Comparing boxes finds overlapping text in seconds, without rendering a frame.
- **Never trust code a model wrote.** It runs with no network, no keys and no way to write files outside its folder.

## More

[Plan](plan.md) · [Contracts between parts](docs/CONTRACTS.md) · [Product](docs/PRODUCT.md) · [Design](docs/DESIGN.md) · [Security](docs/SECURITY.md)

ScrollXiv is not connected to arXiv, alphaXiv or 3Blue1Brown. Videos are AI-generated and may contain mistakes. MIT license.
