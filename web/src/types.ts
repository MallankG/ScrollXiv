/** Data shapes from docs/CONTRACTS.md. */
export type Video = {
  id: string
  url: string
  thumbnail: string
  captions: string
  title: string
  takeaway: string
  duration: number
  width: number
  height: number
  published_at: string
}

export type Paper = {
  id: string
  title: string
  authors: string[]
  summary: string
  topics: string[]
  code_url: string | null
  published_at: string
  /** When Hugging Face featured it, often days after arXiv. */
  featured_at: string | null
  votes: number
  comments: number
  stars: number
  stars_gained: number
  likes: number
  saves: number
  requests: number
  hot: number
  reason: string | null
  video: Video | null
}

export type SourcePassage = { id: string; section: string; text: string }

export type TimelineEntry = {
  beat: string
  scene: string
  start: number
  end: number
  say: string
  sources: SourcePassage[]
}

export type PaperDetail = Paper & {
  abstract: string
  license: string | null
  arxiv_url: string
  timeline: TimelineEntry[]
  similar: Paper[]
}

export type Candidate = Paper & { embedding: string | null; quality: number }
export type CandidateFile = { generated_at: string; dim: number; items: Candidate[] }
export type Page<T> = { items: T[]; next_cursor: string | null }
export type SearchPage = Page<Paper> & { source?: 'id' | 'index' | 'huggingface' }
export type ReactionKind = 'like' | 'save' | 'request'
export type ReactionCounts = { likes: number; saves: number; requests: number }
export type EventKind =
  | 'impression'
  | 'start'
  | 'half'
  | 'finish'
  | 'skip'
  | 'open_paper'
  | 'open_sources'
  | 'share'
  | 'not_interested'
export type ReportReason = 'wrong' | 'unreadable' | 'copyright' | 'other'
