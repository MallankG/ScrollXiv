# Making videos

The video maker runs on your computer. It reads a paper, writes a script, checks the facts, makes the voice, animates it and sends the result to your site for approval.

## Set it up (macOS)

You need [Homebrew](https://brew.sh), [uv](https://docs.astral.sh/uv/) and [Docker Desktop](https://www.docker.com/products/docker-desktop/) or Colima. All are free for personal use.

```bash
brew install uv ffmpeg
```

Build the locked-down render image. It includes Manim and LaTeX, so the first build is slow:

```bash
docker build -t scrollxiv-render render-image
```

Install the video maker with its voice:

```bash
cd generator && uv sync --extra voice
```

Add your keys. The file explains where to get each one for free:

```bash
cd generator && cp .env.example .env
```

Check everything. It tells you in plain words what is missing:

```bash
cd generator && uv run scrollxiv-gen doctor
```

**Keep billing off** on the Google and Z.ai accounts. The program only uses models on its free list, but it cannot see whether you switched billing on.

## Make one video

```bash
cd generator && uv run scrollxiv-gen make 1706.03762
```

If it stops, run the same command again. Finished steps are saved and are not repeated.

| It says | Meaning |
|---|---|
| Free limit reached | Today's free model calls are used up. Run it again after the time shown |
| A person needs to look | A sentence could not be proven from the paper. Read the message, or choose another paper |

Send it to your site:

```bash
cd generator && uv run scrollxiv-gen publish out/1706.03762
```

Then open `/admin` on your site, watch it, check the sources, and approve it.

## Let it work through the queue

Papers that people ask for, and the most popular new ones, line up on your site. This takes them one at a time:

```bash
cd generator && uv run scrollxiv-gen work
```

Stop it with Ctrl-C. The unfinished job goes back into the queue.

## Write a script by hand

A storyboard is a JSON file. Look at `generator/storyboards/1706.03762.json`. Rendering one uses no AI models at all:

```bash
cd generator && uv run scrollxiv-gen render storyboards/1706.03762.json --passages storyboards/1706.03762.passages.json
```

## Check quality

`evals/` holds 20 test papers and a scoring sheet. Run it after changing a prompt, a model or a template:

```bash
cd generator && uv run scrollxiv-gen eval
```
