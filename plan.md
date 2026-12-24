# ScrollXiv: build plan

ScrollXiv turns arXiv papers into 2-minute animated explainer videos and shows them in a feed you scroll through.

Written 2026-12-24. Prices and versions were checked that day. Numbers marked **measured** come from a quick test on a 4-core cloud machine with no GPU. Numbers marked **estimate** are not tested yet.

## 1. What we are building

On 23 November 2026, alphaXiv announced that GLM-5.4 can turn an arXiv paper into a 2-minute video in the style of 3Blue1Brown, and put videos for trending papers on its homepage. They have not said how their system works, so this is our own design.

There are two parts:

1. **The generator.** Takes an arXiv ID, gives back a finished video with narration and captions.
2. **The feed.** A website where you scroll from one paper video to the next.

**What makes ours different:** alphaXiv already has the basic idea. Our angle is trust. Every sentence in a video links to the passage of the paper it came from, so a viewer can tap and check it.

### In version 1

- Daily videos for trending papers, mostly AI and computer science
- Scrolling feed, plus one shareable page per paper
- Captions, and a "where does this come from?" panel
- A review screen, where a person approves each video before it goes live

### Not in version 1

- User accounts, comments, follows
- Letting anyone generate a video for any paper (comes in Phase 6, because each one costs money)
- Mobile apps, other languages, vertical 9:16 video

## 2. How a video gets made

The model does not draw pixels. It writes Python code for **Manim**, the open-source animation library that began as 3Blue1Brown's own tool. We run that code to get the video. This keeps text and formulas sharp, and lets us fix one scene without redoing the rest.

```
arXiv ID
  1. Fetch       get the paper text and details
  2. Understand  pick the one idea worth explaining
  3. Storyboard  split into 5 to 7 scenes, write the narration
  4. Fact-check  compare every sentence with the paper
  5. Speak       turn the narration into audio, get exact timings
  6. Animate     write Manim code for each scene, using those timings
  7. Check       run the code, find errors and overlaps, fix them
  8. Assemble    join scenes, audio and captions into one MP4
  9. Review      a person approves it, then it goes live
```

Two choices matter most here:

- **Audio comes before animation.** We know how long each sentence takes to say, so the animation is written to fit it. Doing it the other way round causes sound and picture to drift apart.
- **Facts are checked before animation.** Changing a sentence is cheap. Changing it after rendering is not.

### Step details

**1. Fetch.** Use arXiv's HTML version when there is one, because it keeps sections and formulas. Otherwise read the PDF with Docling. Split the text into passages and give each an ID such as `s3.p2` (section 3, paragraph 2). Save the exact version (`v1`, `v2`), since papers change.

**2. Understand.** One model call reads the whole paper and returns: the problem, the key idea, a simple analogy, one worked example, the main result, and the limits. It must choose *one* idea. Trying to cover everything is the easiest way to make a bad 2-minute video.

**3. Storyboard.** One model call returns the plan as JSON (format in section 4). Default shape:

| Part | Time | Job |
|---|---|---|
| Hook | 0:00 to 0:12 | A question or a surprising fact |
| Problem | 0:12 to 0:30 | What was hard before |
| Key idea | 0:30 to 1:20 | Built up step by step with a small example |
| Result | 1:20 to 1:45 | One number or one chart |
| Limits | 1:45 to 2:00 | What it does not solve, then the paper title |

Aim for 280 to 310 words. The test voice spoke at about 169 words a minute (**measured**), and we need room for pauses.

**4. Fact-check.** Two checks:

- Plain code: every number in the narration or on screen must appear in the cited passage.
- A separate model call: for each sentence, does the cited passage support it? Answers are yes, partly or no. Anything but yes gets rewritten, up to 2 times. If it still fails, the video stops and is marked for a person.

**5. Speak.** Use Kokoro, a small free voice model that runs on an ordinary CPU. It made 51 seconds of audio in 22 seconds and returns the start and end time of each word (**measured**), which also gives us captions. Write formulas the way they are spoken: "d k", not `d_k`.

**6. Animate.** One model call per scene, all running at once. Each call gets its scene, the timings, our style rules, and the list of our helper functions (section 5).

**7. Check.** In this order, cheapest first:

1. Does the code parse, and does it use only allowed imports?
2. Dry run without drawing: does it crash, does anything leave the frame, does any text overlap? A small dry run took 1.7 seconds and caught both kinds of layout problem (**measured**).
3. Low-quality render. Send a few still frames to GLM-5.4, which can read images, and ask whether they are clear and match the storyboard.

Failures go back to the model with the exact error, up to 3 times. After that, use a **fallback scene**: a clean template with a title, key points and the formula. One bad scene should never kill a whole video.

**8. Assemble.** Render in 1080p at 30 fps, join with FFmpeg, set even loudness, and create the MP4, thumbnail and caption file.

**9. Review.** The reviewer sees the video next to the narration and its source passages. They can approve, reject, or redo one scene with a note.

## 3. Tech choices

| Part | Choice | Why |
|---|---|---|
| Language model | GLM-5.4 through OpenRouter | 1M-token context, reads images, has an API. One setting switches to another model |
| Animation | Manim Community 0.22.1 | Stable and documented. Pin the version, because models often mix up old and new Manim code |
| Voice | Kokoro 0.9.4 | Free, Apache 2.0 license, gives word timings |
| Generator and API | Python 3.12, FastAPI, Pydantic | Same language as Manim |
| Database and job queue | Postgres (Supabase) | A jobs table is enough. No Redis or Celery needed at this size |
| Video files | Cloudflare R2 | No download fees, which matters for video |
| Website | Next.js on Vercel | Paper pages need to load fast and show previews when shared |
| Generator host | One Linux VM with Docker, 4+ cores, 8+ GB RAM | Must run untrusted code in locked-down containers, which many app hosts do not allow |

Two setup traps found in testing:

- **Use Python 3.12.** On 3.13, pip only offered an old Kokoro (0.7.16).
- **Pin torch to 2.8.0.** Kokoro 0.9.4 crashed with torch 2.16 and worked with 2.8.0. Keep the voice step in its own environment, separate from Manim.

GLM-5.4 can also get stuck thinking for too long, which Z.ai says itself. Set a token limit and a timeout on every call.

## 4. Main data formats

### Storyboard

This JSON is the contract between all the steps. Check it with Pydantic every time it is created.

```json
{
  "arxiv_id": "1706.03762v7",
  "title": "How attention replaced recurrence",
  "one_idea": "Each word looks directly at every other word",
  "scenes": [
    {
      "id": "s1",
      "purpose": "hook",
      "visual": "A row of word tiles. One tile lights up and lines reach out to the others.",
      "beats": [
        {
          "id": "s1.b1",
          "say": "Every word in a sentence asks a question of every other word.",
          "show": "Lines grow from the word 'it' to all other tiles",
          "sources": ["s3.p2"]
        }
      ]
    }
  ]
}
```

A **beat** is one sentence plus what happens on screen while it is spoken.

### Database tables

| Table | Main columns |
|---|---|
| `papers` | arxiv_id, version, title, authors, abstract, categories, license, published_at |
| `passages` | paper_id, passage_id, section, text |
| `videos` | paper_id, status, storyboard, video_url, thumbnail_url, captions_url, duration, cost_usd, model, prompt_version, published_at |
| `scenes` | video_id, scene_id, code, status, attempts, last_error, used_fallback |
| `jobs` | kind, payload, status, attempts, run_after, locked_at, error |
| `events` | video_id, anonymous_id, kind (start, 25%, 50%, 75%, finish, open_source, open_paper), created_at |

Video status goes: `queued`, `running`, `needs_review`, `published`. It can also end as `rejected` or `failed`.

Passages are kept for checking. The site shows only short quotes with a link to arXiv, never the full text.

### API

| Route | Use |
|---|---|
| `GET /feed?cursor=` | Next videos in the feed |
| `GET /papers/{arxiv_id}` | One paper, its video and its sources |
| `POST /events` | Record watch progress |
| `GET /admin/review` | Videos waiting for approval |
| `POST /admin/videos/{id}/approve` and `/reject` | Review actions |
| `POST /admin/scenes/{id}/redo` | Redo one scene with a note |
| `POST /admin/generate` | Start a video by arXiv ID |

Admin routes need a login. Everything else is public.

## 5. Our animation helper library

This is the most important part for quality. If the model writes raw Manim every time, each video looks different and text lands on top of other text. So we build a small library, `scrollxiv_kit`, and tell the model to use it first and raw Manim only when needed.

- **Theme:** one dark background, 5 colors, 2 fonts, fixed text sizes. Each color keeps one meaning for the whole video.
- **Screen zones:** title, main, side and caption areas. Objects are placed in zones, not at guessed coordinates. The caption area always stays empty.
- **Ready-made parts:** `TokenRow`, `Matrix`, `NeuralNet`, `FlowDiagram`, `BarCompare`, `LinePlot`, `FormulaBuild` (reveals a formula piece by piece), `Callout`, `Timeline`.
- **Timing:** `with self.beat("s1.b1"):` gives a block the exact length of its sentence. It adds a pause if the animation is short, and reports an error if it is too long.
- **Layout checker:** the dry-run check from step 7. It must allow overlaps that are meant to be there, such as a label inside a box.

The checker is worth real effort. The SGA paper (arXiv 2607.18116) tested this kind of geometry check, and people preferred its results over the raw output in 84.4% of comparisons, and over a check based on a vision model in 65.0%.

Make our own look. Do not use the 3Blue1Brown name, characters or voice, and do not suggest a connection.

## 6. The feed

- One video per screen, and scrolling snaps to the next.
- On a phone held upright: the 16:9 video on top, with title, a one-line takeaway and buttons below. Turned sideways: full screen.
- Videos start muted, because browsers block autoplay with sound. Captions are on by default. One tap turns sound on for the rest of the session.
- Load only the current and next video.
- Buttons: sources, open on arXiv, save (kept in the browser), share.
- The sources panel follows the video and shows the passage behind the current sentence.
- Each paper has a page at `/abs/{arxiv_id}`, matching arXiv's URL shape, with a preview image for sharing.
- Every video carries the label "AI-generated. May contain mistakes." and a report button.
- Keyboard controls, visible focus, and respect for the reduced-motion setting.

Plain MP4 files are enough. A 15-second 1080p test clip was under 0.5 MB (**measured**, without audio), so a full video should be about 5 to 10 MB (**estimate**). Adaptive streaming can wait.

**Feed order in version 1:** newest and most trending first, skipping what this browser has already seen. Use watch data for ranking only once there is enough of it.

**Finding papers:** Hugging Face's `daily_papers` feed supports `sort=trending` and returns votes and GitHub stars (**tested**). It also returns papers that are months old, so add an age limit. Keep it behind a small `PaperSource` interface so it can be swapped.

## 7. Safety and rules

### Running code written by a model

Treat it as hostile. A paper could even contain hidden text that tries to steer the model. Each render runs in a Docker container with:

- no network, no secrets, no access to the database
- a non-root user, a read-only file system, and one temporary output folder
- limits on CPU, memory, processes and time (5 minutes)
- LaTeX shell commands turned off

API keys stay in the main worker, never in the render container.

### arXiv rules

- Metadata API: at most one request every 3 seconds, one connection at a time, counted across all our machines.
- Use `export.arxiv.org` for automated downloads.
- Do not store PDFs or source files for others to download. Link to arXiv.
- Do not suggest that arXiv endorses the project.

### Copyright

Most arXiv papers do not allow reuse of their text or figures. So: explain in our own words, draw our own visuals, quote only short passages, and always credit and link the paper. Copy a figure only when the paper's license is CC BY, CC BY-SA or CC0. Offer authors an easy way to request a fix or removal. Get proper legal advice before making money from this.

### Spending

Set a limit per video and per day in code. When the limit is reached, the job stops.

## 8. Cost and speed

GLM-5.4 on OpenRouter costs about $1.40 per million input tokens and $4.40 per million output tokens at most providers.

| Per video (all estimates) | Input tokens | Output tokens |
|---|---|---|
| Understand and storyboard | 80k | 18k |
| Fact-check | 40k | 5k |
| Write 7 scenes | 56k | 56k |
| Fix scenes, one round each | 84k | 42k |
| Look at frames | 42k | 14k |
| **Total** | **about 300k** | **about 135k** |

That is about **$1 per video**. Long thinking could push it to $2 or $3, so start with a $3 limit per video. At 5 videos a day, that is roughly $150 to $450 a month, plus hosting.

Machine time for a 2-minute video:

- Voice: about 1 minute (scaled from the test)
- Final render: about 1.5 minutes for simple scenes (scaled from 10.4 seconds for a 15-second clip). Busy scenes will take longer
- Whole process with model calls and fixes: 10 to 20 minutes (**estimate**)

Replace these guesses with real numbers at the end of Phase 2.

## 9. Repo layout

```
ScrollXiv/
  plan.md
  README.md              includes "Why" and "What I learned"
  docs/
    PRODUCT.md           who it is for, what it should and should not do
    DESIGN.md            look and feel, for the site and the videos
    SECURITY.md          what we protect and what we do not worry about
  generator/
    scrollxiv/
      fetch/  understand/  storyboard/  factcheck/
      speak/  animate/  check/  assemble/
      llm.py             the only file that talks to a model
      cli.py
    prompts/             one file per prompt, with a version number
    tests/
  kit/                   the scrollxiv_kit helper library and its tests
  render-image/          Dockerfile for the locked-down renderer
  api/                   FastAPI app and job worker
  web/                   Next.js site
  evals/                 test papers, scoring rules, results
```

## 10. Build order

Each phase ends with something that works. Do not start the next one until "done when" is true. The hard part is video quality, so the website comes after it.

### Phase 0: Setup

- [ ] Create the folders, linting, tests and GitHub Actions
- [ ] Write short versions of the three `docs/` files
- [ ] Pick a license
- [ ] Get an OpenRouter key and set a spending limit there
- [ ] Build the render image with Manim, LaTeX and FFmpeg

**Done when:** a "hello" scene renders inside the locked-down container, both locally and in CI.

### Phase 1: One great video, made by hand

Make a video for "Attention Is All You Need" (1706.03762). Write the storyboard and scene code by hand or with a coding assistant, not with the pipeline.

- [ ] Build the theme, zones, timing helper and first 5 parts of the kit
- [ ] Voice step with word timings and captions
- [ ] Assemble step

**Done when:** you would happily share the video, and sound and picture stay within 0.2 seconds of each other.

This comes first because it sets the quality target, and it becomes the example we show the model.

### Phase 2: The automatic pipeline

- [ ] Fetch, understand, storyboard, fact-check
- [ ] Scene writing with the fix loop and fallback scenes
- [ ] Layout checker
- [ ] Save every step to disk, so a failed run continues where it stopped
- [ ] Log cost, time and number of fixes for each video

**Done when:** `scrollxiv make <arxiv_id>` finishes at least 8 of 10 different papers with no manual edits.

### Phase 3: Make it good

- [ ] Choose 20 test papers: methods, theory, benchmarks, systems, and some outside AI
- [ ] Score every video with the checklist in section 11
- [ ] Add the frame check, and grow the kit based on what fails most
- [ ] Compare GLM-5.4 with one other model on the same papers

**Done when:** the section 11 targets are met on all 20 papers. If they are not met after a few rounds, narrow the scope to the paper types that work.

### Phase 4: The website

- [ ] Database, storage and public API
- [ ] Feed, paper page and sources panel
- [ ] Review screen
- [ ] Watch events

**Done when:** the 20 test videos play smoothly in the feed on a real iPhone and a real Android phone, and the next video starts within 1 second on 4G.

### Phase 5: Run it daily and launch

- [ ] Worker on the VM, daily trending job, spending limits
- [ ] Alerts for failed jobs, high cost and an empty review queue
- [ ] Backups, report button, author removal request
- [ ] Record a demo and write the README

**Done when:** it has run for 7 days in a row, producing at least 3 approved videos a day, with nobody logging in to fix it.

### Phase 6: After launch

In this order, only if people use it:

1. Request a video for any paper, with sign-in and a daily limit
2. Skip human review for videos with top automatic scores
3. Vertical 9:16 versions (needs new layouts, not just cropping)
4. Personal feed by topic
5. More languages
6. "Ask this paper a question" under each video

## 11. How we judge quality

A person scores each test video. Automatic checks help, but do not replace this.

| Check | Target |
|---|---|
| Wrong claims about the paper | 0 |
| Overlapping, cut-off or unreadable text | 0 |
| Viewer can explain the main idea after one watch | at least 4 of 5 people |
| Animation helps explain, not just decorate (1 to 5) | average 4 or more |
| Scenes that used the fallback | under 10% |
| Length | 1:45 to 2:15 |
| Cost | under $3 |

Rerun the 20 papers whenever a prompt, the model or the kit changes, and keep the results in `evals/`. Normal CI uses saved model replies, so it stays free and fast.

After launch, the main number to watch is **the share of started videos that are watched to the end**. The second is how often people open the paper.

## 12. Main risks

| Risk | Plan |
|---|---|
| Video says something false | Sources for every sentence, two fact checks, human review, report button |
| Videos look messy or all the same | Helper library, layout checker, 20-paper test set |
| Model writes broken Manim code | Pinned version, examples in the prompt, fix loop, fallback scenes |
| Some papers do not suit animation | Score papers before generating, and skip poor fits |
| alphaXiv does it better | Compete on checkable sources and the scroll experience |
| Model price or access changes | All model calls go through `llm.py` |
| Costs jump | Limits per video and per day |

## 13. Decisions for you

The plan works with these defaults. Change any of them before the phase shown.

| Question | Default | Needed by |
|---|---|---|
| Which topics first? | AI and computer science | Phase 2 |
| Review every video by hand at launch? | Yes | Phase 4 |
| Monthly budget? | $150, about 2 to 5 videos a day | Phase 5 |
| Public or private repo, and which license? | Not decided | Phase 0 |

## Sources

- alphaXiv announcement: https://x.com/askalphaxiv/status/2124901790193967187
- GLM-5.4 docs: https://docs.z.ai/guides/llm/glm-5.4
- GLM-5.4 prices: https://openrouter.ai/z-ai/glm-5.4
- arXiv API terms: https://info.arxiv.org/help/api/tou.html
- arXiv automated downloads: https://info.arxiv.org/help/bulk_data.html
- Similar work worth reading before Phase 2:
  - Manimator, paper to Manim: https://arxiv.org/abs/2507.14306
  - Code2Video, planner, coder and critic: https://arxiv.org/abs/2510.01174
  - SGA, layout checking: https://arxiv.org/abs/2607.18116
  - ManiBench, common Manim code mistakes: https://arxiv.org/abs/2603.13251
