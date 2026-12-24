-- ScrollXiv database. Dates are ISO 8601 UTC text ("2026-12-24T19:00:00Z").
CREATE TABLE papers (
  id TEXT PRIMARY KEY,                -- arXiv id without version, e.g. 1706.03762
  version INTEGER,
  title TEXT NOT NULL,
  authors TEXT NOT NULL DEFAULT '[]', -- JSON array of names
  abstract TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',   -- one or two plain sentences for the card
  topics TEXT NOT NULL DEFAULT '[]',  -- JSON array of ids from shared/topics.json
  license TEXT,
  code_url TEXT,
  published_at TEXT NOT NULL,         -- when it was submitted to arXiv
  featured_at TEXT,                   -- when Hugging Face featured it, often days later
  added_at TEXT NOT NULL,
  embedding TEXT,                     -- base64 of 384 int8 values
  votes INTEGER NOT NULL DEFAULT 0,
  comments INTEGER NOT NULL DEFAULT 0,
  stars INTEGER NOT NULL DEFAULT 0,
  stars_gained INTEGER NOT NULL DEFAULT 0,
  likes INTEGER NOT NULL DEFAULT 0,
  saves INTEGER NOT NULL DEFAULT 0,
  requests INTEGER NOT NULL DEFAULT 0,
  starts INTEGER NOT NULL DEFAULT 0,
  finishes INTEGER NOT NULL DEFAULT 0,
  hot REAL NOT NULL DEFAULT 0,
  video_id TEXT,                      -- the published video, if any
  fresh_at TEXT GENERATED ALWAYS AS (max(published_at, coalesce(featured_at, ''))) VIRTUAL
);
CREATE INDEX papers_hot ON papers(hot DESC);
CREATE INDEX papers_fresh ON papers(fresh_at DESC);
CREATE INDEX papers_video ON papers(video_id) WHERE video_id IS NOT NULL;

CREATE VIRTUAL TABLE papers_search USING fts5(
  title, authors, abstract, content='papers', content_rowid='rowid', tokenize='porter unicode61'
);
CREATE TRIGGER papers_ai AFTER INSERT ON papers BEGIN
  INSERT INTO papers_search(rowid,title,authors,abstract) VALUES (new.rowid,new.title,new.authors,new.abstract);
END;
CREATE TRIGGER papers_ad AFTER DELETE ON papers BEGIN
  INSERT INTO papers_search(papers_search,rowid,title,authors,abstract) VALUES ('delete',old.rowid,old.title,old.authors,old.abstract);
END;
CREATE TRIGGER papers_au AFTER UPDATE OF title,authors,abstract ON papers
WHEN old.title<>new.title OR old.authors<>new.authors OR old.abstract<>new.abstract BEGIN
  INSERT INTO papers_search(papers_search,rowid,title,authors,abstract) VALUES ('delete',old.rowid,old.title,old.authors,old.abstract);
  INSERT INTO papers_search(rowid,title,authors,abstract) VALUES (new.rowid,new.title,new.authors,new.abstract);
END;

CREATE TABLE paper_stats (            -- one snapshot per paper per day
  paper_id TEXT NOT NULL, date TEXT NOT NULL,
  votes INTEGER NOT NULL DEFAULT 0, comments INTEGER NOT NULL DEFAULT 0, stars INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (paper_id, date)
) WITHOUT ROWID;

CREATE TABLE similar (
  paper_id TEXT NOT NULL, similar_id TEXT NOT NULL, score REAL NOT NULL,
  PRIMARY KEY (paper_id, similar_id)
) WITHOUT ROWID;

-- Every video ever made is kept here, including rejected and replaced ones.
-- The feeds are built from the rows with status 'published'.
CREATE TABLE videos (
  id TEXT PRIMARY KEY,
  paper_id TEXT NOT NULL REFERENCES papers(id),
  status TEXT NOT NULL CHECK (status IN ('needs_review','published','rejected','replaced','evicted')),
  title TEXT NOT NULL,
  takeaway TEXT NOT NULL DEFAULT '',
  video_key TEXT NOT NULL,
  thumbnail_key TEXT NOT NULL,
  captions_key TEXT NOT NULL,
  duration REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, bytes INTEGER NOT NULL,
  storyboard TEXT NOT NULL,           -- full storyboard JSON
  timeline TEXT NOT NULL,             -- JSON [{beat,scene,start,end,say,sources:[{id,section,text}]}]
  scenes TEXT NOT NULL DEFAULT '[]',  -- JSON [{id,template,attempts,used_fallback}]
  model TEXT NOT NULL DEFAULT '', prompt_version TEXT NOT NULL DEFAULT '',
  review_note TEXT,
  created_at TEXT NOT NULL, published_at TEXT
);
CREATE INDEX videos_status ON videos(status, published_at DESC);
CREATE INDEX videos_paper ON videos(paper_id);

CREATE TABLE media (                  -- every file in R2, used for the storage guard
  key TEXT PRIMARY KEY, bytes INTEGER NOT NULL, content_type TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE jobs (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('make_video','redo_scene')),
  paper_id TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}',
  priority REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed')),
  attempts INTEGER NOT NULL DEFAULT 0,
  run_after TEXT, locked_until TEXT, locked_by TEXT, error TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX jobs_queue ON jobs(status, priority DESC);
CREATE UNIQUE INDEX jobs_one_open_per_paper ON jobs(paper_id, kind) WHERE status IN ('queued','running');

CREATE TABLE reactions (              -- like, save, request: at most one per device
  paper_id TEXT NOT NULL, device TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('like','save','request')),
  created_at TEXT NOT NULL,
  PRIMARY KEY (paper_id, device, kind)
) WITHOUT ROWID;

CREATE TABLE events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device TEXT NOT NULL, paper_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('impression','start','half','finish','skip','open_paper','open_sources','share','not_interested')),
  seconds REAL, created_at TEXT NOT NULL
);                                    -- no index: it would double the writes, and ids are already in time order

CREATE TABLE reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  paper_id TEXT NOT NULL, reason TEXT NOT NULL CHECK (reason IN ('wrong','unreadable','copyright','other')),
  details TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, resolved_at TEXT
);

CREATE TABLE search_cache (query TEXT PRIMARY KEY, results TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
