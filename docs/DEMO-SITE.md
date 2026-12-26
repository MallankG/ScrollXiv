# The demo site on Vercel and Render

Two free services share the work:

- **Vercel** serves the app, the files your browser runs.
- **Render** runs the API, the program that answers questions such as "which videos come next?"

```
Browser -> scrollxiv.vercel.app
             /api, /media and /abs  -> passed on to scrollxiv-api.onrender.com
             everything else        -> files from web/
```

Passing requests on like this is called a **rewrite**. The browser sees one address, so no extra security rules are needed.

The API is written for Cloudflare. On Render it runs in **Miniflare**, Cloudflare's own tool for running Workers on a normal computer. So the demo runs the same code as the real site.

## Set it up

**1. Render.** Open this link, sign in, and press **Deploy Blueprint**:

https://render.com/deploy?repo=https://github.com/MallankG/ScrollXiv

A **Blueprint** is the file `render.yaml`. It asks for one server on the free plan and makes random secret tokens for you. The build adds the sample papers and demo videos.

**2. Check it.** This should print `"ok":true` and 99 videos:

```bash
curl https://scrollxiv-api.onrender.com/api/health
```

If Render gave you another address, put it in `web/vercel.json`, in the three places that name the old one.

**3. Vercel.** Import the repo, choose `web` as the root directory, and deploy. The rest is in `web/vercel.json`. If your address is not `scrollxiv.vercel.app`, change `PUBLIC_URL` on Render to yours, so shared links point to the right place.

**4. Test the live site:**

```bash
cd web && BASE_URL=https://scrollxiv.vercel.app npm run e2e:real
```

## Good to know

- Render's free server sleeps after 15 minutes without visitors. Waking it can take a minute.
- 96 of the 99 videos have scripts written by an AI agent. Programs checked every number against the paper, but no person has read every script. Watch before you trust, and press Report if one is wrong.
- The papers are a snapshot from 25 December 2026. New Today counts days, so it runs empty after a few days. The daily job on Cloudflare fixes that.
- Every restart brings back the sample data. Likes, reports and new videos are gone.
- The server sees all visitors as coming from Vercel, so they share the limits meant for one visitor: 150 searches and 150 likes or other actions a minute.
- The tokens are in the Render dashboard, under **Environment**. `ADMIN_TOKEN` opens `/admin`.
