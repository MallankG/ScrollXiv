# Cloudflare, from zero

This guide teaches the Cloudflare parts ScrollXiv uses, then walks you through putting the app online. You do not need to know anything about Cloudflare first.

- Part 1: the ideas (10 minutes of reading)
- Part 2: try it on your computer, with no account
- Part 3: put it online
- Part 4: everyday tasks
- Part 5: when something goes wrong
- Part 6: small exercises that make it stick

## Part 1: the ideas

### What Cloudflare is

Cloudflare runs computers in hundreds of cities. Normally you rent one server in one place and look after it. Here you hand Cloudflare your code, and it runs in a city near each visitor. There is no server to update, restart or pay for while nobody visits.

### The five pieces we use

| Piece | Plain meaning | You may know it as | In ScrollXiv |
|---|---|---|---|
| **Worker** | A function that answers web requests | A FastAPI app | `worker/`, the whole API |
| **Static assets** | Files sent as they are | A folder served by nginx | The built React app |
| **D1** | A database | SQLite, reached over the network | Papers, videos, search, jobs |
| **R2** | Storage for big files | Amazon S3 | The MP4 files, thumbnails and captions |
| **Cron trigger** | Runs your Worker on a schedule | A cron job | Refreshes the feeds every hour |

**Wrangler** is the command-line tool that controls all of these. `workers.dev` is the free web address you get.

### How one swipe travels

```
1. Phone asks for /api/feed/videos
2. The nearest Cloudflare city starts our Worker
3. Worker asks D1: "published videos, newest first"
4. Worker replies with JSON. Each item has a link such as /media/3f9a.mp4
5. Phone asks for /media/3f9a.mp4
6. Worker reads that file from R2 and streams it back
```

### Why videos live in two places

Every video made is saved in the database, and the feed is built from the database. But the database holds a **row about** the video, not the video file:

| D1, table `videos` | R2 |
|---|---|
| Title, paper, length, status, narration, sources, file name | The MP4 itself |
| Quick to search and sort | Good at large files |
| 500 MB per database on the free plan | 10 GB on the free plan |

Fifty videos would fill the database if we put the files in it. Nearly every video app splits things this way.

Each row has a status: `needs_review`, `published`, `rejected`, `replaced` or `evicted`. Rows are never deleted, so you keep a full history. The feed shows only `published`.

### Bindings: how a Worker reaches the other pieces

In FastAPI you would open a database connection with a URL and a password. In a Worker you list the database in the config file, and Cloudflare hands it to your code, ready to use. This is called a **binding**. There is no password to leak.

```jsonc
// worker/wrangler.jsonc
"d1_databases": [{ "binding": "DB", "database_name": "scrollxiv", "database_id": "..." }]
```

```ts
const row = await env.DB.prepare("SELECT title FROM papers WHERE id = ?").bind(id).first();
```

Always use `?` and `.bind()`. Gluing text into SQL lets strangers run their own commands.

### Three rules that surprise people

1. **A Worker forgets everything.** Each request may run on a different machine. Keep nothing in global variables. Put it in D1 or R2.
2. **Local and online are separate.** `wrangler dev` uses a pretend D1 and R2 on your computer. Commands touch the real ones only when you add `--remote`.
3. **CPU time is not waiting time.** The free plan gives 10 milliseconds of CPU per request. Waiting for D1 or R2 does not count. Heavy sums do, which is why ranking happens in the browser and videos are made on your Mac.

### Free limits that matter

| Limit | Free plan | What happens past it |
|---|---|---|
| Worker requests | 100,000 a day, resets at midnight UTC | Errors until the reset |
| CPU per request | 10 ms | That request fails |
| Static files | Unlimited | Nothing |
| D1 rows read / written | 5 million / 100,000 a day | Database errors until the reset |
| D1 size | 500 MB per database | New writes fail |
| R2 storage | 10 GB | **Can be billed**, so we stop at 8 GB |
| R2 downloads | Free | Nothing |

Workers and D1 on the free plan stop when the limit is reached. They do not send a bill. R2 is the one to watch.

"Rows read" counts rows the database **looks at**, not rows it returns. Without an index, finding one paper among 50,000 costs 50,000 rows. That is why the migration file creates indexes.

## Part 2: try it on your computer

You need Node 22.18 or newer. You do not need an account for this part.

Build the app:

```bash
cd web && npm ci && npm run build
```

Prepare the Worker and its local secrets:

```bash
cd worker && npm ci && cp .dev.vars.example .dev.vars
```

Create the local database tables:

```bash
cd worker && npm run db:migrate:local
```

Start it, then open http://localhost:8787:

```bash
cd worker && npm run dev
```

In a second terminal, add some real papers:

```bash
cd worker && npm run seed:local
```

Add the three demo videos. Run this in the main folder:

```bash
WORKER_TOKEN=dev-worker-token ADMIN_TOKEN=dev-admin-token node scripts/load-demo.ts
```

Reload the page and open **New Today, Videos**. You just did what the video maker does: files went to R2, rows went to D1, and the feed was built from the rows.

Look inside the local database:

```bash
cd worker && npx wrangler d1 execute scrollxiv --local --command "SELECT id, title FROM papers LIMIT 5"
```

## Part 3: put it online

About 20 minutes the first time. Run these inside `worker/`.

**1. Make an account** at https://dash.cloudflare.com/sign-up. The free plan is enough.

**2. Turn on R2.** In the dashboard, open **R2 object storage** and follow the steps. Cloudflare may ask for a card here. While you are there, set up a billing alert if the dashboard offers one.

**3. Connect your computer.** This opens your browser:

```bash
npx wrangler login
```

Check it worked:

```bash
npx wrangler whoami
```

**4. Create the database:**

```bash
npx wrangler d1 create scrollxiv
```

It prints a `database_id`. Copy it into `wrangler.jsonc`, over the placeholder. This id is not a secret, so it is fine in a public repo.

**5. Create the file storage:**

```bash
npx wrangler r2 bucket create scrollxiv-media
```

**6. Create the tables in the real database:**

```bash
npm run db:migrate:remote
```

**7. Put it online.** The first time, it asks you to choose your `workers.dev` name:

```bash
npm run deploy
```

It prints your address, such as `https://scrollxiv.yourname.workers.dev`.

**8. Set the three secrets.** Make a different long random value for each one. This command prints one:

```bash
openssl rand -hex 32
```

Each of these asks you to paste a value. Save the first two in your password manager.

```bash
npx wrangler secret put ADMIN_TOKEN
```

```bash
npx wrangler secret put WORKER_TOKEN
```

```bash
npx wrangler secret put DEVICE_SALT
```

- `ADMIN_TOKEN` opens the review page at `/admin`.
- `WORKER_TOKEN` lets your Mac and the daily job send papers and videos.
- `DEVICE_SALT` scrambles visitor ids. Never change it later, or everyone's likes can be counted twice.

**9. Check it.** Use your own address:

```bash
curl https://scrollxiv.yourname.workers.dev/api/health
```

You should see `"ok":true`.

**10. Add the demo videos to your real site.** Run this in the main folder, with your own address. It asks for your two tokens without showing them or saving them in your shell history:

```bash
read -rs "WORKER_TOKEN?WORKER_TOKEN: " && read -rs "ADMIN_TOKEN?ADMIN_TOKEN: " && export WORKER_TOKEN ADMIN_TOKEN && SCROLLXIV_API=https://scrollxiv.yourname.workers.dev node scripts/load-demo.ts
```

**11. Let GitHub do it from now on.** This gives you automatic deploys and the daily paper update. Both only run from the `main` branch.

- In the Cloudflare dashboard, go to your API tokens and create one from the **Edit Cloudflare Workers** template. Add the permission **Account, D1, Edit**, and limit it to your account.
- In the GitHub repo, open **Settings, Secrets and variables, Actions** and add these **secrets**: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `WORKER_TOKEN`, and `HF_TOKEN` (a free read token from Hugging Face).
- On the **Variables** tab, add `SCROLLXIV_API` with your site address.
- Open the **Actions** tab, choose **Daily papers**, and press **Run workflow** to fill the site with real papers.

## Part 4: everyday tasks

| I want to | Do this in `worker/` |
|---|---|
| Watch live logs | `npx wrangler tail` |
| Ask the real database something | `npx wrangler d1 execute scrollxiv --remote --command "..."` |
| Undo a bad deploy | `npx wrangler rollback` |
| Change the tables | Add `migrations/0002_name.sql`. Never edit an old one. Then `npm run db:migrate:remote` |
| Back up the database | `npx wrangler d1 export scrollxiv --remote --output backup.sql` |
| See usage | Dashboard, then Workers, D1 or R2 |

Handy questions for the real database:

```sql
-- how many videos in each state?
SELECT status, count(*) FROM videos GROUP BY status;
-- how much storage is used, in MB?
SELECT sum(bytes) / 1000000 FROM media;
-- what is waiting to be made?
SELECT paper_id, status, attempts, error FROM jobs ORDER BY priority DESC LIMIT 10;
```

## Part 5: when something goes wrong

| You see | It usually means | Fix |
|---|---|---|
| `no such table` | Tables were not created there | Run the migrate command for the right place, local or remote |
| `Couldn't find a D1 DB` | Placeholder `database_id` still in the config | Step 4 above |
| 401 from `/api/admin` or `/api/worker` | Wrong or missing token | Set the secret again |
| Error 1027 or 429 | 100,000 requests used today | Wait for midnight UTC |
| Error 1101 | Our code crashed | `npx wrangler tail`, then repeat the action |
| Error 1102 | Used more than the CPU limit | Do less work in that request |
| 507 when uploading a video | The 8 GB guard | Reject or remove old videos |
| Blank page on your computer after `npm run build` | The local server lost track of the new files | Stop `npm run dev` and start it again |
| Old version still showing | The app is cached on your device | Close all tabs of the site and open it again |

## Part 6: exercises

1. **Read a row.** Run the local app, like a paper, then find your like in the `reactions` table.
2. **Add a route.** Make `GET /api/hello` return your name. Write a test for it first.
3. **Add a column.** Create a second migration that adds `note TEXT` to `papers`, and apply it locally.
4. **Explain a query.** Put `EXPLAIN QUERY PLAN` in front of a feed query. Look for `USING INDEX`. `SCAN` means it reads every row.
5. **Break it safely.** Put a wrong token in a request and trace, in the code, why you got a 401.
6. **Follow one video.** In `/admin`, reject a demo video. Check its `status` in the `videos` table, then see that it left the feed.

If you can do these six, you can say honestly that you have built and run something on Cloudflare.

## Read more, in this order

1. Workers, first steps: https://developers.cloudflare.com/workers/get-started/guide/
2. D1, first steps: https://developers.cloudflare.com/d1/get-started/
3. R2 from the command line: https://developers.cloudflare.com/r2/get-started/cli/
4. Limits: https://developers.cloudflare.com/workers/platform/limits/
5. Prices: https://developers.cloudflare.com/workers/platform/pricing/ , https://developers.cloudflare.com/d1/platform/pricing/ , https://developers.cloudflare.com/r2/pricing/
6. Deploying from GitHub: https://developers.cloudflare.com/workers/ci-cd/external-cicd/github-actions/
