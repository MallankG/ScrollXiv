/** SQL pieces shared by the places that rank papers. They read columns of `papers`. */

const AGE_HOURS = `max(0, (julianday('now') - julianday(papers.fresh_at)) * 24)`

export const HOT = `((ln(1 + votes) + 0.8 * ln(1 + stars_gained) + 0.5 * ln(1 + comments) + ln(1 + likes + saves + requests))
  / pow(${AGE_HOURS} + 12, 0.8))`

/**
 * Stars now minus stars in the oldest snapshot of the last 7 days. Snapshots without stars are skipped,
 * because the first known count of an old repository is not a gain.
 */
export const STARS_GAINED = `max(0, papers.stars - coalesce((SELECT s.stars FROM paper_stats s
  WHERE s.paper_id = papers.id AND s.date >= date('now', '-7 days') AND s.stars > 0 ORDER BY s.date LIMIT 1), papers.stars))`

/** Votes start when a paper is published or featured, so all votes of a paper from this week are new. For older ones we compare with our oldest snapshot of the week. */
export const VOTES_GAINED = `CASE WHEN papers.fresh_at >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-7 days') THEN papers.votes
  ELSE max(0, papers.votes - coalesce((SELECT s.votes FROM paper_stats s
    WHERE s.paper_id = papers.id AND s.date >= date('now', '-7 days') ORDER BY s.date LIMIT 1), papers.votes)) END`

/** Jobs an admin asked for. Automatic ones stay far below: their priority is the hot score plus the number of requests. */
export const TOP_PRIORITY = 1000
