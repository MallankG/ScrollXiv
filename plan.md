# ScrollXiv: build plan

ScrollXiv is reels for research. You swipe through short, vertical, animated videos that explain arXiv papers.

**Status: version 1 is built and its automatic tests pass.** What is left needs your accounts, your Mac or real viewers. Those boxes are open in section 12.

Updated 2026-12-24. Free limits and versions were checked that day. **Measured** means we ran a quick test on a 4-core machine with no GPU. **Estimate** means not tested yet.

**Ground rules**

- Everything runs on free plans. No paid fallback anywhere. When a free limit is reached, work waits until the next day.
- Public repo, MIT license.

## 1. What we are building

| Part | What it does |
|---|---|
| **For You** | Endless vertical feed, picked for each viewer by our recommendation engine |
| **New Today** | Separate feed of new papers worth watching, ranked by popularity and how fast they are rising |
| **Search** | Find any paper by title, author, topic or arXiv link |
| **Saved** | Papers you kept, stored on your own device |
| **Generator** | Turns an arXiv paper into a video of about 2 minutes |

**What makes it different:** alphaXiv already shows paper videos on its homepage. We add a reels-style feed made for you, and trust: every sentence in a video links to the passage it came from.

### The free limits shape the design

We can make only a few videos a day for free, but hundreds of new papers appear daily. So the feed has two kinds of item:

- **Video:** the full animated explainer.
- **Paper card:** a full-screen swipeable card with the title, a short summary, topic, votes and code link. It has a "Want a video" button.

The papers with the most requests get their videos made next. This way the feed and search feel full from day one.

### Not in version 1

Accounts, comments, native mobile apps, other languages, instant video for any paper.

## 2. The whole system

```
GitHub Actions, short daily job
   get new papers -> embed -> tag -> find similar
                              |
                              v
Cloudflare (free) ----------------------------------
   Worker: website and API     D1: database and search
   builds the feeds hourly    R2: video files
                ^                        |
                | upload                 v
Your Mac: video maker              Viewer's browser
   script, voice, animation        ranks the For You feed,
   checks, render                  caches videos
```

| Part | Choice | Free limit |
|---|---|---|
| Website | React and Vite, installable as a web app | Static files are free on Workers |
| API | Cloudflare Worker (TypeScript, Hono) | 100,000 requests a day, 10 ms of CPU each |
| Database and search | Cloudflare D1, which is SQLite | 5 million rows read and 100,000 written a day, 500 MB per database |
| Video storage | Cloudflare R2 | 10 GB, 10 million reads a month, no download fees |
| Daily paper job | GitHub Actions | Free on public repos |
| Video maker | Your Mac, in Docker | Free |
| Animation | Manim Community 0.22.1 | Open source |
| Voice | Kokoro 0.9.4 | Open source, runs on a CPU |
| Embeddings | `bge-small-en-v1.5` | Open source (MIT), runs on a CPU |
| Language models | Free tiers, see section 7 | A few videos a day |
| Web address | `scrollxiv.<account>.workers.dev` | Free. A custom domain costs money |

An **embedding** is a list of numbers that describes what a text is about. Papers on similar topics get similar numbers.

**Why not Supabase and Vercel?** Supabase pauses free projects after about a week of low activity and has a 5 GB download limit, which video would use up quickly. Keeping it all on Cloudflare is simpler. Vercel and Render's free plan are used only for a demo copy that starts fresh at every restart, see `docs/DEMO-SITE.md`.

**Why not render on GitHub Actions?** It would work, but the terms rule out jobs that are a heavy burden on their servers or part of a serverless app, and breaking them can get an account suspended. We use Actions only for tests, deploys and one short daily job. Rendering stays on the Mac. If the Mac is off, the feeds still update and only new videos wait.

**R2 warning:** Cloudflare may ask for a card to turn R2 on, and going over the free limit can be billed. So our code refuses uploads past 8 GB and removes the least-watched videos first. If you do not want to add a card at all, see section 14.

## 3. The reels experience

- One item fills the screen. Swipe up for the next, and it snaps into place.
- Videos are true vertical, 1080 by 1920, not cropped from wide ones. A vertical test scene rendered cleanly (**measured**).
- Tap to pause, double-tap to like, hold for 2x speed, drag the bar to seek.
- Right-side buttons: like, save, sources, share, "not interested".
- Bottom: title, authors, a one-line takeaway, topic tags, and "Read on arXiv".
- Starts muted, since browsers block autoplay with sound. Captions are on. One tap turns sound on for the session.
- Swipe left opens **details**: the abstract, similar papers, and the source passage for each sentence.
- On a computer: video in the centre, details on the right, arrow keys to move.
- Every video shows "AI-generated. May contain mistakes." and a report button.
- Works with keyboard and screen readers, and respects the reduced-motion setting.

Each paper has its own page at `/abs/{arxiv_id}`, matching arXiv's URL shape, with a preview image for sharing.

**Smooth scrolling:** keep only 3 video players on the page (previous, current, next) and reuse them. Otherwise phones run out of memory.

## 4. New Today: papers to watch

Three tabs: **Today**, **This week**, and **Rising** (gaining attention fastest).

### Signals, all free

| Signal | Source |
|---|---|
| Votes and comments | Hugging Face daily papers |
| GitHub stars, and stars gained since yesterday | Hugging Face shows the total, we save it daily and compare |
| Likes, saves and video requests | Our own viewers |

### Score

```
interest = 1.0 * log(1 + votes)
         + 0.8 * log(1 + stars gained in the last day)
         + 0.5 * log(1 + comments)
         + 1.0 * log(1 + our likes, saves and requests)

hot score = interest / (age in hours + 12) ^ 0.8
```

The logs stop one huge number from winning everything. Dividing by age lets fresh papers rise. These weights are starting guesses, so keep them in one config file.

### Rules

- **Today** only shows papers from the last 48 hours. This matters: Hugging Face's own trending list included a paper from July when we tested it in December.
- At most 3 papers from one topic in the top 10.
- Two "early pick" slots for papers with no votes yet that are close to topics now rising.
- Always say why it is there, for example "120 votes, 900 new stars this week".
- Do not use author or university fame. It would only push up names that are already known.

The top papers without a video go to the front of the video queue.

## 5. Recommendation engine: For You

### Main idea: rank inside the browser

The server publishes one shared file of about 600 good candidates and their embeddings, roughly 250 KB. The viewer's browser holds their history and does the ranking.

- **Free:** no server work per viewer, so it fits the 10 ms limit
- **Private:** what someone watches stays on their device
- **Fast:** the feed adjusts right after each swipe

### Step 1: learn what the viewer likes

On the first visit, ask them to pick 3 or more topics. After that, learn from actions:

| Action | Points |
|---|---|
| Saved, or finished the video | +3 |
| Liked, or opened the paper | +2 |
| Watched more than half | +1 |
| Skipped within 3 seconds | -1 |
| "Not interested" | -4 |

Older actions count less, halving every 14 days. Keep up to 5 separate interests per viewer. Averaging someone who likes both robotics and biology would give a mix that matches neither.

### Step 2: score each candidate

```
score = 0.45 * match with the viewer's closest interest
      + 0.20 * popularity
      + 0.15 * freshness
      + 0.10 * quality (how often people finish it)
      + 0.10 * followed topic
      - penalty if similar to something they rejected
```

Put every part on a 0 to 1 scale first. This is needed: similarity scores from our model bunch up around 0.8 to 0.86 even for loosely related papers (**measured**).

### Step 3: mix the feed

- Remove anything already seen.
- No more than 2 items in a row on the same topic.
- About 1 in 8 items is a **surprise** from outside their usual interests, so the feed does not become narrow.
- Prefer videos, with a paper card about every third item.

### Similar papers

The daily job finds the 20 closest papers for each paper and stores the list. In a test with 185 real papers, a paper about agent harnesses correctly matched other harness papers. Embedding took 16.5 seconds, about 11 papers a second, so 500 new papers would take under a minute (**measured**).

### How it gets better

1. **Launch:** the formula above.
2. **After about 10,000 views:** train a small model (logistic regression) in the daily job to learn the weights, and publish them as a file.
3. **Much later:** "people who liked this also liked". This needs many viewers.

Before any change goes live, replay old anonymous sessions and check whether the new version would have ranked the liked papers higher. It must beat both the current version and a plain "most popular" list.

A "Why am I seeing this?" button shows the reason, and "Reset my feed" clears the history.

## 6. Search

One search box, tried in this order:

1. **arXiv ID or link:** go straight to the paper.
2. **Our own index:** D1 full-text search over title, authors and abstract. Title matches count most.
3. **Hugging Face paper search:** used when we have fewer than 5 good results. It is free and answered in 0.3 to 0.4 seconds (**measured**). Papers found this way are added to our index.

- Suggestions while typing, after a short pause so we do not waste requests
- Filters: topic, date, has video, has code
- Sort by best match, newest or most popular
- Results open as a swipeable feed, starting at the tapped paper
- No result? Offer similar topics and a link to search on arXiv

**Size:** a test index used about 2.5 KB per paper (**measured**, made-up text), so 500 MB should hold over 100,000 papers. Start with AI and computer science from the last 12 months. Then remove old papers that nobody saved and that have no video.

## 7. How a video gets made

The model writes code for **Manim**, the animation library that began as 3Blue1Brown's own tool. Running the code creates the video, so text and formulas stay sharp.

```
1. Fetch       paper text, split into passages with IDs
2. Understand  choose the one idea worth explaining
3. Storyboard  5 to 7 scenes with narration, each sentence with its source
4. Fact-check  compare every sentence with the paper
5. Speak       create the audio and get exact timings
6. Animate     build each scene to match those timings
7. Check       find errors and overlapping text, then fix them
8. Render      1080 by 1920, 30 fps, with captions and thumbnail
9. Review      you approve it, then it goes live
```

Audio comes before animation so sound and picture stay together. Facts are checked before animation because changing a sentence is cheap and re-rendering is not.

### Free models

**GLM-5.4 has no free API that we found**, so the free version cannot use it. Free models are weaker, and the design has to make up for that.

| Job | First choice | Backup |
|---|---|---|
| Storyboard and harder animation code | Gemini 3.8 Flash | GLM-4.7-Flash |
| Simple scenes and paper summaries | GLM-4.7-Flash | Gemini 3.5 Flash-Lite |
| Fact-check, always a different model from the writer | GLM-4.7-Flash | Gemini 3.5 Flash-Lite |
| Looking at video frames | GLM-4.6V-Flash | Gemini 3.5 Flash-Lite |

- Google's price page lists these Gemini models as free. It does not give the daily limit. Developers report about 20 requests a day for Flash and 500 for Flash-Lite.
- Search results say Z.ai's price page lists these GLM Flash models as free. We could not open the page to confirm.
- **Phase 0 must check the real limits in your own accounts.**
- Google may use free-tier requests to improve its products. Papers are public, so that is fine. Never send viewer data.
- Never add billing to these accounts, and do not open extra accounts to get around limits.

A video needs about 15 to 20 model calls, so expect **1 to 5 videos a day** (**estimate**).

### Making weaker models good enough

This is the most important part for quality.

- **Fill in templates instead of writing code.** We build a library of ready-made vertical scenes: `TokenRow`, `Matrix`, `NeuralNet`, `FlowDiagram`, `BarCompare`, `LinePlot`, `FormulaBuild`, `Timeline`. The model mostly picks one and fills in the values as JSON.
- **At most 2 custom-code scenes per video.**
- **Fixed screen zones:** title at the top, main visual in the middle, captions below that. Keep the right edge and bottom clear for the app's buttons.
- **Timing helper:** `with self.beat("s1.b1"):` makes each animation exactly as long as its sentence.
- **Layout check without rendering:** a dry run found text that overlapped or left the screen in 1.7 seconds (**measured**). In the SGA paper (arXiv 2607.18116), people preferred videos fixed by this kind of check 84.4% of the time over the raw output.
- **Up to 3 fixes per scene,** then a clean fallback scene. One bad scene never kills a video.

### Fact-checking

- Plain code: every number spoken or shown must appear in the cited passage.
- Model check: does the passage support this sentence? Anything but yes is rewritten, at most twice, then sent to a person.

### Speed

- A 15-second vertical clip rendered in 16 seconds, so 2 minutes of simple scenes is about 2 to 3 minutes. Busy scenes take longer.
- Voice: 51 seconds of audio took 22 seconds. It spoke at about 169 words a minute, so aim for 280 to 310 words.
- The 15-second clip was 0.56 MB without audio. A full video should be 5 to 10 MB, so 8 GB holds roughly 800 to 1,600 videos (**estimate**).

### Setup traps we already hit

- Use Python 3.12. On 3.13, pip only offered an old Kokoro.
- Pin torch to 2.8.0. Kokoro crashed with 2.16.
- Hugging Face returned "too many requests" when we called it without an account. Use a free token, and call it once a day rather than once per viewer.

## 8. Caching

| Layer | What is cached | For how long |
|---|---|---|
| Phone | App files, last 5 videos, saved papers | Until space is needed. Saved cards work offline |
| Phone | Next video loads early, only the start of the one after | While scrolling |
| Browser | Videos and thumbnails | One year. File names contain a hash, so a new version gets a new name |
| Feed files | New Today and the For You candidates, built ahead of time | 1 hour, showing the old one while checking for a new one |
| D1 table | Results from outside search | 24 hours |
| Video maker | Result of every step, keyed by input, prompt and model | Until one of them changes |
| Daily job | Raw replies from arXiv and Hugging Face | 24 hours |

- Caching the video maker's steps saves the most, because model calls are our scarcest resource. Changing one scene reruns only that scene.
- Cloudflare's shared edge cache does not work on `workers.dev` addresses. So the layers above must do the work, and each video request counts toward the 100,000 a day.
- On slow connections or data-saver mode, stop loading ahead and show the thumbnail first.

**Rough capacity:** if a visit uses about 30 requests, that is around 3,000 visits a day (**estimate**). Send watch events in batches, not one by one. If the limit is hit, show saved and cached items with a friendly message.

## 9. Data

Every video made is a row in `videos`, and rows are never deleted. The video feeds are built from the rows with status `published`. The MP4 files are in R2, because the database is limited to 500 MB.

| Table | What it holds |
|---|---|
| `papers` | Title, authors, abstract, topics, dates, votes, stars, score, embedding |
| `papers_search` | Full-text index for search |
| `paper_stats` | One row a day per paper, to spot fast risers |
| `similar` | The most similar papers for each paper |
| `videos` | Status, files, captions, sources, storyboard, length, model |
| `jobs` | Videos waiting to be made |
| `media` | Every file in R2 and its size, for the 8 GB guard |
| `reactions` | Likes, saves and requests, one per device |
| `reports`, `events`, `search_cache` | Problem reports, anonymous watch events, saved search results |

The exact columns are in `worker/migrations/0001_init.sql`, and every request and reply is in `docs/CONTRACTS.md`.

| Route | Use |
|---|---|
| `GET /api/feed/new?tab=today` | New Today, This week or Rising |
| `GET /api/feed/candidates` | Candidate file for For You |
| `GET /api/search?q=` | Search with filters |
| `GET /api/papers/{id}` | Paper, video, sources and similar papers |
| `GET /media/{file}` | Videos and thumbnails, with seeking |
| `POST /api/events` | Batch of watch events |
| `POST /api/papers/{id}/react` | Like, save or ask for a video, once per device |
| `/api/admin/*` | Review, redo a scene, queue. Needs a secret token |
| `/api/worker/*` | The Mac collects jobs and uploads results. Needs a different token |

The Mac always calls the server, never the other way round. So nothing on your home network is opened up.

## 10. Safety and rules

- **Treat model-written code as hostile.** Render in Docker with no network, no secrets, a read-only file system, and limits on time, memory and CPU. A paper can contain hidden text aimed at the model.
- **Public repo:** keys live only in GitHub Secrets, Cloudflare secrets, and a local file that git ignores. Pull requests from strangers never get secrets. Turn on secret scanning.
- **Privacy:** no names or emails, and no tracking across sites. History stays on the device. We receive only anonymous events, and the viewer can turn those off.
- **Fake votes:** limit likes and requests per device and per network address.
- **arXiv:** at most one API request every 3 seconds across all our machines. Use `export.arxiv.org` for downloads. Link to PDFs, never host them.
- **Copyright:** explain in our own words and draw our own visuals. Copy a figure only when the paper's license is CC BY, CC BY-SA or CC0. Always credit and link. Give authors an easy way to ask for removal.
- **Look and name:** do not use the 3Blue1Brown name, characters or voice.

## 11. Repo layout

```
ScrollXiv/
  LICENSE  README.md  plan.md
  docs/          product, design, security, contracts, Cloudflare guide, video guide
  web/           React app: feed, search, saved, recommender
  worker/        Cloudflare Worker: API, media, database migrations
  daily/         Python: fetch papers, embed, tag, find similar
  generator/     Python: paper to video, scene templates, layout checker
  demo/          three finished videos
  render-image/  locked-down Docker image
  evals/         test papers, scoring sheets, results
  .github/       tests, deploy, daily job
```

The README includes "Why" and "What I learned" sections.

## 12. Build order

The feed now comes first, because paper cards make it useful before any video exists. Finish each phase's "done when" before moving on.

### Phase 0: Setup

- [x] Public repo and MIT license
- [x] Folders, tests, GitHub Actions, short versions of the three docs
- [ ] Free accounts: Cloudflare, Hugging Face, Google AI Studio, Z.ai
- [ ] Write down the real free limits from each account
- [x] Render image with Manim, LaTeX and FFmpeg

**Done when** (not checked yet): a blank site is live on `workers.dev`, and a vertical test scene renders inside the locked-down container.

### Phase 1: Papers, New Today and search

- [x] Daily job: fetch, embed, score, find similar papers, build feed files
- [x] Database and search, with the outside fallback
- [x] Swipeable paper cards, New Today tabs, search page, paper page

**Done when** (not checked yet): New Today refreshes by itself for 5 days in a row, and 18 of 20 test searches show the right paper in the top 3.

### Phase 2: One great video, made by hand

- [x] Theme, screen zones, timing helper, 17 templates
- [x] Voice, captions and joining
- [x] A vertical video for "Attention Is All You Need"
- [x] Reels player with loading ahead

**Done when** (not checked yet): you would happily share the video, and it plays smoothly on a real iPhone and a real Android phone.

### Phase 3: Automatic videos

- [x] All nine steps, with step caching and resume
- [x] Layout checker, fix loop, fallback scenes
- [x] Model switcher that respects daily limits
- [x] Review screen

**Done when** (not checked yet): at least 8 of 10 varied papers become a finished video with no manual edits.

### Phase 4: Recommendation engine

- [x] Topic picker, action tracking, scoring in the browser
- [x] Variety rules, surprise items, "why am I seeing this?"
- [x] Replay test against the "most popular" list

**Done when** (not checked yet): in tests with 5 made-up viewers with different tastes, at least 7 of each viewer's first 10 items fit their interests, and no repeats appear.

### Phase 5: Quality and launch

- [ ] Score 20 test papers with section 13
- [x] Caching checks, offline mode, storage guard, report and removal forms
- [x] Alerts by GitHub issue when the daily job fails
- [x] README and three demo videos

**Done when** (not checked yet): it runs for 7 days with no manual fixes other than approving videos, publishes at least 1 video a day, and the bill is $0.

### Later

Learned ranking weights, more languages, "ask this paper a question", optional accounts to sync devices.

## 13. How we judge quality

| Check | Target |
|---|---|
| Wrong claims about the paper | 0 |
| Overlapping, cut-off or hidden text | 0 |
| Viewer can explain the main idea after one watch | 4 of 5 people |
| Scenes that used the fallback | under 15% |
| Next video starts after a swipe | under 0.5 seconds when already loaded |
| Search response from our own index | under 0.3 seconds |
| Monthly cost | $0 |

After launch, watch three numbers: how many videos are watched to the end, how many people return within a week, and how often people open the paper.

Rerun the 20 papers whenever a prompt, a model or a template changes.

## 14. Risks and open choices

| Risk | Plan |
|---|---|
| Free models are not good enough | Templates, checks, human review. If Phase 3 fails its test, make fewer videos and use more hand-made ones |
| A free plan shrinks or ends | Backup models, and all outside services behind small swappable modules |
| Too few videos | Paper cards, and making the most-wanted videos first |
| The site gets popular and hits limits | Caching, batched events, and a friendly limit message |
| The Mac is off | Feeds keep updating, video jobs wait in the queue |
| A false claim gets published | Sources, two checks, human review, report button |

| Choice | Default | Needed by |
|---|---|---|
| Is a card on Cloudflare okay if it is never charged? | Yes, with the 8 GB guard. If not, host videos as a public Hugging Face dataset, after testing seeking and speed | Phase 0 |
| First topics | AI and computer science | Phase 1 |
| Approve every video by hand? | Yes | Phase 3 |

## Sources

- alphaXiv announcement: https://x.com/askalphaxiv/status/2124901790193967187
- GLM-5.4 paid prices: https://openrouter.ai/z-ai/glm-5.4
- Gemini free tier: https://ai.google.dev/gemini-api/docs/pricing
- Gemini limits reported by developers: https://imisofts.com/blog/gemini-api-free-tier-limits/ and https://www.aifreeapi.com/en/posts/gemini-api-rate-limits-per-tier
- Z.ai prices (to confirm): https://docs.z.ai/guides/overview/pricing
- Cloudflare: https://developers.cloudflare.com/workers/platform/pricing/ , https://developers.cloudflare.com/r2/pricing/ , https://developers.cloudflare.com/d1/platform/pricing/
- GitHub Actions terms: https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features
- Supabase limits: https://supabase.com/pricing
- arXiv rules: https://info.arxiv.org/help/api/tou.html and https://info.arxiv.org/help/bulk_data.html
- Similar work: Manimator https://arxiv.org/abs/2507.14306 , Code2Video https://arxiv.org/abs/2510.01174 , SGA https://arxiv.org/abs/2607.18116 , ManiBench https://arxiv.org/abs/2603.13251
