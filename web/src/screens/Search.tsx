import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { usePaged } from '../feed/usePaged'
import { Icon } from '../components/Icon'
import { Loading, Message, ProblemPanel } from '../components/Problem'
import { PaperRow } from '../components/PaperRow'
import { Figure } from '../figures/Figure'
import { api, type SearchFilters } from '../lib/api'
import { link, navigate } from '../lib/router'
import { arxivId } from '../lib/text'
import { plain } from '../lib/tex'
import { topicLabel, topics } from '../lib/topics'
import { ListFeed } from './ListFeed'
import { BackButton } from './PaperPage'

const SUGGEST_AFTER_MS = 200
const AGES = [
  { label: 'Any time', days: 0 },
  { label: 'Past week', days: 7 },
  { label: 'Past month', days: 30 },
  { label: 'Past year', days: 365 },
]
type Params = { q: string; topic: string; has_video: boolean; has_code: boolean; days: number; sort: 'best' | 'new' | 'popular' }

export function readParams(p: URLSearchParams): Params {
  const sort = p.get('sort')
  const topic = p.get('topic') ?? ''
  const days = Number(p.get('days'))
  return {
    q: p.get('q') ?? '',
    topic: topics.some((t) => t.id === topic) ? topic : '',
    has_video: p.get('has_video') === '1',
    has_code: p.get('has_code') === '1',
    days: AGES.some((a) => a.days === days) ? days : 0,
    sort: sort === 'new' || sort === 'popular' ? sort : 'best',
  }
}

function toUrl(p: Params, open?: string): string {
  const out = new URLSearchParams()
  if (p.q) out.set('q', p.q)
  if (p.topic) out.set('topic', p.topic)
  if (p.has_video) out.set('has_video', '1')
  if (p.has_code) out.set('has_code', '1')
  if (p.days) out.set('days', String(p.days))
  if (p.sort !== 'best') out.set('sort', p.sort)
  if (open) out.set('open', open)
  return `/search${out.size ? `?${out}` : ''}`
}

function toFilters({ days, ...rest }: Params): SearchFilters {
  return { ...rest, since: days ? new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10) : undefined }
}

export function Search({ params }: { params: URLSearchParams }) {
  const p = readParams(params)
  const open = params.get('open')
  const active = !!(p.q || p.topic || p.has_video || p.has_code || p.days)
  if (active && open) return <OpenResults key={toUrl(p, open)} params={p} open={open} />
  return (
    <div className="page search-page">
      <h1 className="sr-only">Search</h1>
      <SearchBox key={p.q} params={p} />
      <Filters params={p} />
      {active ? <Results key={toUrl(p)} params={p} /> : <Browse />}
    </div>
  )
}

function SearchBox({ params }: { params: Params }) {
  const [text, setText] = useState(params.q)
  const [suggestions, setSuggestions] = useState<{ id: string; title: string }[]>([])
  const [picked, setPicked] = useState(-1)
  const [open, setOpen] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const listId = useId()

  useEffect(() => {
    const q = text.trim()
    if (q.length < 2 || q === params.q || arxivId(q)) return setSuggestions([])
    const abort = new AbortController()
    const timer = setTimeout(() => {
      api.suggest(q, abort.signal).then(({ items }) => {
        setSuggestions(items)
        setPicked(-1)
      }, () => {}) // suggestions are a bonus, search itself reports problems
    }, SUGGEST_AFTER_MS)
    return () => {
      clearTimeout(timer)
      abort.abort()
    }
  }, [text, params.q])

  const shown = open && suggestions.length > 0

  function submit(event: FormEvent) {
    event.preventDefault()
    const choice = shown ? suggestions[picked] : undefined
    if (choice) return navigate(`/abs/${choice.id}`)
    const q = text.trim()
    const id = arxivId(q)
    if (id) return navigate(`/abs/${id}`)
    setOpen(false)
    input.current?.blur()
    navigate(toUrl({ ...params, q }))
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'Escape' && shown) {
      event.preventDefault()
      setOpen(false)
    }
    const move = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0
    if (!move || !suggestions.length) return
    event.preventDefault()
    setOpen(true)
    setPicked((i) => (i + move + suggestions.length + 1 + 1) % (suggestions.length + 1) - 1)
  }

  return (
    <form role="search" className="search-box" onSubmit={submit}>
      <Icon name="search" />
      <input
        ref={input} type="search" value={text} placeholder="Words or an arXiv link" aria-label="Search papers" enterKeyHint="search"
        autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={300}
        role="combobox" aria-expanded={shown} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={shown && picked >= 0 ? `${listId}-${picked}` : undefined}
        onChange={(e) => {
          setText(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={onKeyDown}
      />
      <button type="submit" className="button primary">Search</button>
      <ul id={listId} role="listbox" aria-label="Suggestions" className="suggestions" hidden={!shown}>
        {suggestions.map((s, i) => (
          <li
            key={s.id} id={`${listId}-${i}`} role="option" aria-selected={i === picked}
            onMouseDown={(e) => e.preventDefault()} // keeps focus, so the click still lands
            onClick={() => navigate(`/abs/${s.id}`)}
          >{plain(s.title)}</li>
        ))}
      </ul>
    </form>
  )
}

function Filters({ params }: { params: Params }) {
  const change = (part: Partial<Params>) => navigate(toUrl({ ...params, ...part }), { replace: true })
  return (
    <div className="filters" role="group" aria-label="Filters">
      <Select label="Topic" value={params.topic} on={!!params.topic} onChange={(topic) => change({ topic })} options={[['', 'All topics'], ...topics.map((t) => [t.id, t.label] as const)]} />
      <Select label="Date" value={String(params.days)} on={params.days > 0} onChange={(d) => change({ days: Number(d) })} options={AGES.map((a) => [String(a.days), a.label])} />
      <button type="button" className="chip" aria-pressed={params.has_video} onClick={() => change({ has_video: !params.has_video })}>Has video</button>
      <button type="button" className="chip" aria-pressed={params.has_code} onClick={() => change({ has_code: !params.has_code })}>Has code</button>
      <Select label="Sort by" value={params.sort} on={params.sort !== 'best'} onChange={(sort) => change({ sort: sort as Params['sort'] })} options={[['best', 'Best match'], ['new', 'Newest'], ['popular', 'Most popular']]} />
    </div>
  )
}

type SelectProps = { label: string; value: string; on: boolean; options: (readonly [string, string])[]; onChange: (value: string) => void }
const Select = ({ label, value, on, options, onChange }: SelectProps) => (
  <select className={`chip ${on ? 'on' : ''}`} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
    {options.map(([id, text]) => <option key={id} value={id}>{text}</option>)}
  </select>
)

const Browse = () => (
  <section>
    <h2>Browse by topic</h2>
    <div className="topic-grid">
      {topics.map(({ id, label }) => (
        <a key={id} {...link(`/search?topic=${id}`)}><Figure topic={id} seed={id} /><span>{label}</span></a>
      ))}
    </div>
  </section>
)

const useSearch = (params: Params) => usePaged(toUrl(params), (cursor) => api.search(toFilters(params), cursor))

/** The results as a feed, starting at the tapped paper. */
function OpenResults({ params, open }: { params: Params; open: string }) {
  const list = useSearch(params)
  const [moved, setIndex] = useState<number | null>(null)
  const start = list.items.findIndex((p) => p.id === open)
  const lost = list.status === 'ready' && start < 0
  useEffect(() => {
    // An old link to a paper that is no longer on the first page.
    if (lost) navigate(`/abs/${open}`, { replace: true })
  }, [lost, open])
  if (start < 0 && list.status !== 'problem') return <Loading />
  return (
    <div className="with-back">
      <BackButton to={toUrl(params)} />
      <ListFeed
        list={{ ...list, index: moved ?? start, setIndex }} empty={null}
        end={<Message topic="reasoning" title="That was the last result"><a className="button primary" {...link(toUrl(params))}>Back to the results</a></Message>}
      />
    </div>
  )
}

function Results({ params }: { params: Params }) {
  const list = useSearch(params)
  const { items, status, problem, cursor } = list
  if (!items.length) {
    if (status === 'problem') return <ProblemPanel problem={problem ?? 'failed'} onRetry={list.retry} />
    if (status === 'ready') return <NoResults params={params} />
    return <Loading label="Searching" />
  }
  return (
    <section aria-label="Results">
      <p className="quiet" role="status">{resultLine(params, items.length, !!cursor)}</p>
      <div className="rows">{items.map((p) => <PaperRow key={p.id} paper={p} to={toUrl(params, p.id)} />)}</div>
      {status === 'problem' && <p role="alert" className="notice">More results did not load. <button type="button" className="text-button" onClick={list.retry}>Try again</button></p>}
      {cursor && status !== 'problem' && <button type="button" className="button wide" onClick={list.more} disabled={status === 'loading'}>{status === 'loading' ? 'Loading' : 'Show more'}</button>}
    </section>
  )
}

function resultLine({ q, topic }: Params, n: number, more: boolean): string {
  const about = [q && `for “${q}”`, topic && `in ${topicLabel(topic)}`].filter(Boolean).join(' ')
  return `${n}${more ? ' or more' : ''} ${n === 1 && !more ? 'paper' : 'papers'} ${about}`.trim()
}

function NoResults({ params }: { params: Params }) {
  const words = params.q.toLowerCase().split(/\s+/).filter((w) => w.length > 2)
  const close = topics.filter((t) => words.some((w) => t.label.toLowerCase().includes(w)))
  const offer = close.length ? close : topics.filter((t) => t.id !== params.topic).slice(0, 4)
  const filtered = params.topic || params.has_video || params.has_code || params.days > 0
  return (
    <Message topic="reasoning" title="No papers found" body={filtered ? 'Try fewer filters, or one of these topics.' : 'Try other words, or one of these topics.'}>
      {params.q && filtered && <a className="button primary" {...link(toUrl({ ...params, topic: '', has_video: false, has_code: false, days: 0 }))}>Remove filters</a>}
      {offer.map((t) => <a key={t.id} className="button" {...link(`/search?topic=${t.id}`)}>{t.label}</a>)}
      {params.q && <a className="button" href={`https://arxiv.org/search/?${new URLSearchParams({ query: params.q, searchtype: 'all' })}`} target="_blank" rel="noreferrer">Search on arXiv <Icon name="out" size={16} /></a>}
    </Message>
  )
}
