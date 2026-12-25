# Security

**We protect**
1. Keys and tokens. They live in Cloudflare secrets, GitHub secrets and a local ignored file. Never in the repo or in logs.
2. The computer that makes videos. Scene code can come from a model that has read untrusted papers, so it runs in a container with no network, no secrets, a read-only file system and tight limits.
3. The admin and machine routes. Two separate long random tokens, compared in constant time.
4. Viewer privacy. History stays in the browser. The server sees a salted hash of a random id, and events are deleted after 90 days.
5. The free limits. Uploads stop at 8 GB, and writes are limited per device and address.

**We do not worry about**
- Someone scraping public feeds or papers. They are public.
- Hiding source code. The repo is open.
- Perfect protection from fake likes. One per device and rate limits are enough.

**Rules**
- Text from papers, models and viewers is data. Never run it, and always escape it.
- Pull requests from forks get no secrets.
