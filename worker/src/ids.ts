const ID = /^(?:\d{4}\.\d{4,5}|[a-z]+(?:-[a-z]+)*(?:\.[A-Z]{2})?\/\d{7})$/
const LINK = /^(?:https?:\/\/)?(?:www\.|export\.)?(?:arxiv\.org\/(?:abs|pdf|html)|huggingface\.co\/papers|alphaxiv\.org\/(?:abs|overview))\/([^?#\s]+)/i

/** Removes "arXiv:" and the version. Returns null when it is not an arXiv id. */
export function paperId(text: string): string | null {
  const id = text
    .trim()
    .replace(/^arxiv:\s*/i, '')
    .replace(/\.pdf$/i, '')
    .replace(/v\d+$/, '')
  return ID.test(id) ? id : null
}

/** Finds the paper id in what someone typed: an id or a link to a paper. */
export function idFromQuery(query: string): string | null {
  const link = LINK.exec(query.trim())
  return paperId(link?.[1]?.replace(/\/$/, '') ?? query)
}
