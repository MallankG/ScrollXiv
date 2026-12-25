import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import { clearDetails } from './feed/details'
import { forYou, restartForYou } from './feed/for-you'
import { playback } from './feed/playback'
import { clearLists } from './feed/usePaged'
import { resetSoundChoice } from './feed/VideoStage'
import { navigate } from './lib/router'
import { counts, events, library, muted, prefs, profile, toast } from './lib/state'
import { emptyProfile } from './recommender'
import { candidate, detail, paper, TOPICS, video } from './test/data'
import { mockApi } from './test/server'
import type { TimelineEntry } from './types'

const CAPTIONS = 'WEBVTT\n\n00:00.000 --> 00:03.000\nEvery word looks at every other.\n\n00:03.000 --> 00:09.000\nMost looks are wasted.'
const timeline: TimelineEntry[] = [
  { beat: 's1.b1', scene: 's1', start: 0, end: 3, say: 'Every word looks at every other.', sources: [{ id: 'a', section: 'Abstract', text: 'Cost grows as $O(n^2)$.' }] },
  { beat: 's1.b2', scene: 's1', start: 3, end: 9, say: 'Most looks are wasted.', sources: [{ id: 'b', section: '3 Results', text: 'We find 71% unused.' }] },
]
const many = (n: number) => Array.from({ length: n }, (_, i) => candidate(`2612.${10000 + i}`, { topics: [TOPICS[i % 14]!], hot: n - i, video: i % 2 ? video(`2612.${10000 + i}`) : null }))
const standard = () => ({
  '/api/feed/candidates': { generated_at: '', dim: 384, items: many(60) },
  '/api/feed/new': { items: [paper('2612.1', { title: 'First new' }), paper('2612.2', { title: 'Second new' })], next_cursor: null },
  '/api/papers/': (c: { path: string }) => detail(c.path.split('/')[3]!, { timeline }),
  '/api/events': {},
  '/media/': CAPTIONS,
})

const open = (path: string) => {
  history.replaceState(null, '', path)
  return render(<App />)
}
const active = () => document.querySelector<HTMLElement>('article.active')!
const next = () => fireEvent.keyDown(window.document.body, { key: 'ArrowDown' })
const welcomed = (topics: string[] = ['vision']) => prefs.set((p) => ({ ...p, topics, welcomed: true }))

beforeEach(() => {
  restartForYou()
  clearLists()
  clearDetails()
  resetSoundChoice()
  prefs.set({ topics: [], welcomed: false, shareActivity: true, captions: true, dataSaver: false })
  library.set({ liked: [], requested: [], saved: [], waiting: [] })
  profile.set(emptyProfile())
  counts.set({})
  toast.set(null)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
})

describe('first visit', () => {
  it('asks for three topics, then starts a feed that fits them', async () => {
    mockApi(standard())
    open('/')
    const start = screen.getByRole('button', { name: 'Pick 3 more' })
    expect(start).toBeDisabled()
    for (const name of ['Robotics', 'Speech and audio', 'Learning theory']) await userEvent.click(screen.getByRole('button', { name }))
    await userEvent.click(screen.getByRole('button', { name: 'Start scrolling' }))
    expect(await screen.findByRole('feed')).toBeInTheDocument()
    expect(prefs.get().topics).toEqual(['robotics', 'audio', 'theory'])
    const first = forYou.get().items.slice(0, 10).map((i) => i.paper.topics[0]!)
    expect(first.filter((t) => prefs.get().topics.includes(t)).length).toBeGreaterThanOrEqual(7)
  })
  it('can be skipped', async () => {
    mockApi(standard())
    open('/')
    await userEvent.click(screen.getByRole('button', { name: 'Skip' }))
    expect(await screen.findByRole('feed')).toBeInTheDocument()
  })
})

describe('the feed', () => {
  it('never has more than three players, and only the current item can be reached', async () => {
    const all = many(30).map((c) => ({ ...c, video: video(c.id) }))
    mockApi({ ...standard(), '/api/feed/candidates': { generated_at: '', dim: 384, items: all } })
    welcomed()
    open('/')
    await screen.findByRole('feed')
    for (let i = 0; i < 6; i++) {
      expect(document.querySelectorAll('video').length).toBeLessThanOrEqual(3)
      expect(document.querySelectorAll('article:not([inert])')).toHaveLength(1)
      next()
    }
    expect(document.querySelectorAll('video')).toHaveLength(3)
    expect(active()).toHaveAttribute('aria-posinset', '7')
  })

  it('keeps the item on screen in place while the rest is ranked again', async () => {
    mockApi(standard())
    welcomed()
    open('/')
    await screen.findByRole('feed')
    const place = forYou.get().items.findIndex((i) => i.paper.topics[0] !== 'vision')
    for (let i = 0; i < place; i++) next()
    const before = forYou.get().items.map((i) => i.paper.id)
    await userEvent.click(within(active()).getByRole('button', { name: /^Save/ }))
    const after = forYou.get().items.map((i) => i.paper.id)
    expect(after.slice(0, place + 2)).toEqual(before.slice(0, place + 2))
    expect(after).not.toEqual(before)
    expect(active().dataset['paper']).toBe(before[place])
  })

  it('"Not interested" moves on, teaches the feed, and can be undone', async () => {
    mockApi(standard())
    welcomed()
    open('/')
    await screen.findByRole('feed')
    const id = active().dataset['paper']!
    await userEvent.click(within(active()).getByRole('button', { name: 'Not interested' }))
    expect(active().dataset['paper']).not.toBe(id)
    expect(profile.get().signals).toMatchObject([{ id, kind: 'not_interested' }])
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }))
    expect(profile.get().signals).toEqual([])
  })

  it('counts a quick swipe as a skip, and a slow one as seen', async () => {
    mockApi(standard())
    welcomed()
    open('/')
    await screen.findByRole('feed')
    const [first, second] = forYou.get().items.map((i) => i.paper.id)
    next()
    expect(profile.get().signals).toMatchObject([{ id: first, kind: 'skip' }])
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 5000)
    next()
    clock.mockRestore()
    expect(profile.get().signals).toHaveLength(1)
    expect(profile.get().seen).toEqual([first, second])
  })

  it('says why an item is there', async () => {
    mockApi(standard())
    welcomed()
    open('/')
    await screen.findByRole('feed')
    const item = forYou.get().items.findIndex((i) => i.paper.topics[0] === 'vision')
    for (let i = 0; i < item; i++) next()
    await userEvent.click(within(active()).getByRole('button', { name: /Why am I seeing this/ }))
    expect(within(screen.getByRole('dialog')).getByText('You follow Computer vision')).toBeInTheDocument()
  })

  it('likes once per tap, shows the count at once, and sends it', async () => {
    const { find } = mockApi({ ...standard(), '/api/papers/2612.1/react': { likes: 9, saves: 2, requests: 0 } })
    open('/new')
    await screen.findByRole('feed')
    await userEvent.click(within(active()).getByRole('button', { name: 'Like, 3' }))
    expect(await within(active()).findByRole('button', { name: 'Like, 9' })).toHaveAttribute('aria-pressed', 'true')
    expect(find('/api/papers/2612.1/react')[0]!.body).toMatchObject({ kind: 'like', on: true, device: expect.stringMatching(/^[0-9a-f-]{36}$/) })
    expect(library.get().waiting).toEqual([])
  })

  it('keeps a like made offline and sends it later', async () => {
    const api = mockApi({ ...standard(), '/api/papers/2612.1/react': 'offline' })
    open('/new')
    await screen.findByRole('feed')
    await userEvent.click(within(active()).getByRole('button', { name: /^Like/ }))
    expect(within(active()).getByRole('button', { name: 'Like, 4' })).toBeInTheDocument()
    expect(library.get().waiting).toHaveLength(1)
    api.routes['/api/papers/2612.1/react'] = { likes: 4, saves: 2, requests: 0 }
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
    act(() => void window.dispatchEvent(new Event('offline')))
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
    act(() => void window.dispatchEvent(new Event('online')))
    await waitFor(() => expect(library.get().waiting).toEqual([]))
  })

  it('asks for a video once', async () => {
    const { find } = mockApi({ ...standard(), '/api/papers/2612.1/react': { likes: 3, saves: 2, requests: 1 } })
    open('/new')
    await screen.findByRole('feed')
    await userEvent.click(within(active()).getByRole('button', { name: 'Want a video' }))
    expect(within(active()).getByRole('button', { name: 'Video requested' })).toBeDisabled()
    expect(find('/api/papers/2612.1/react')[0]!.body).toMatchObject({ kind: 'request' })
  })

  it('links to arXiv and counts opening as interest', async () => {
    mockApi(standard())
    open('/new')
    await screen.findByRole('feed')
    const read = within(active()).getByRole('link', { name: 'Read on arXiv' })
    expect(read).toHaveAttribute('href', 'https://arxiv.org/abs/2612.1')
    fireEvent.click(read)
    expect(profile.get().signals).toMatchObject([{ id: '2612.1', kind: 'open_paper' }])
  })

  it('loads the next page near the end without repeats, then says it is finished', async () => {
    const page = (from: number, cursor: string | null) => ({ items: Array.from({ length: 4 }, (_, i) => paper(`p${from + i}`)), next_cursor: cursor })
    const { find } = mockApi({ ...standard(), '/api/feed/new': (c: { path: string }) => (c.path.includes('cursor=c1') ? page(3, null) : page(0, 'c1')) })
    open('/new')
    await waitFor(() => expect(active()).toHaveAttribute('aria-setsize', '7'))
    expect(find('/api/feed/new').map((c) => c.path)).toEqual(['/api/feed/new?tab=today', '/api/feed/new?tab=today&cursor=c1'])
    for (let i = 0; i < 7; i++) next()
    expect(active()).toBeNull()
    expect(screen.getByText('You are all caught up')).toBeVisible()
  })
})

describe('videos', () => {
  const withVideo = () => mockApi({ ...standard(), '/api/feed/new': { items: [paper('2612.1', { video: video('clip', { duration: 10 }) }), paper('2612.2')], next_cursor: null } })
  const player = () => document.querySelector('video')!
  const tick = (time: number) => {
    Object.defineProperty(player(), 'duration', { configurable: true, value: 10 })
    player().currentTime = time
    fireEvent.timeUpdate(player())
  }
  const tap = async (times = 1) => {
    const area = document.querySelector('.video-touch')!
    for (let i = 0; i < times; i++) {
      fireEvent.pointerDown(area, { button: 0, clientX: 50, clientY: 50, pointerId: 1 })
      fireEvent.pointerUp(area, { clientX: 50, clientY: 50, pointerId: 1 })
    }
    await act(() => new Promise((r) => setTimeout(r, 300)))
  }

  it('starts muted with captions, the first tap turns sound on, the next one pauses', async () => {
    withVideo()
    open('/new')
    await screen.findByRole('feed')
    expect(player().paused).toBe(false)
    expect(player().muted).toBe(true)
    expect(player()).toHaveAttribute('playsinline')
    act(() => tick(0.1))
    expect(await screen.findByText('Every word looks at every other.', { selector: '.caption span' })).toBeInTheDocument()
    await tap()
    expect(player().muted).toBe(false)
    expect(player().paused).toBe(false)
    await tap()
    expect(player().paused).toBe(true)
    expect(muted.get()).toBe(false)
  })

  it('a double tap likes and does not pause', async () => {
    withVideo()
    open('/new')
    await screen.findByRole('feed')
    await tap(2)
    expect(library.get().liked).toEqual(['2612.1'])
    expect(player().paused).toBe(false)
  })

  it('watching to the end counts as finished', async () => {
    const add = vi.spyOn(events, 'add')
    withVideo()
    open('/new')
    await screen.findByRole('feed')
    for (let t = 0; t <= 10; t++) act(() => tick(t))
    expect(profile.get().signals.map((s) => s.kind)).toEqual(['finish'])
    expect(add.mock.calls.map((c) => c[1])).toEqual(['impression', 'start', 'half', 'finish'])
  })

  it('waits for a tap when data should be saved', async () => {
    prefs.set((p) => ({ ...p, dataSaver: true }))
    withVideo()
    open('/new')
    await screen.findByRole('feed')
    expect(player().paused).toBe(true)
    expect(player()).toHaveAttribute('preload', 'none')
    await userEvent.click(screen.getByRole('button', { name: 'Play video' }))
    expect(player().paused).toBe(false)
  })

  it('says so when a video does not load', async () => {
    withVideo()
    open('/new')
    await screen.findByRole('feed')
    fireEvent.error(player())
    expect(screen.getByRole('alert')).toHaveTextContent('This video did not load.')
    await userEvent.click(within(screen.getByRole('alert')).getByRole('button', { name: 'Try again' }))
    expect(player().paused).toBe(false)
  })

  it('shows the source of the sentence now playing, and jumps to a sentence', async () => {
    withVideo()
    open('/new')
    await screen.findByRole('feed')
    await userEvent.click(within(active()).getByRole('button', { name: 'Sources' }))
    const panel = screen.getByRole('dialog', { name: 'Sources and details' })
    await within(panel).findByRole('heading', { name: 'Where this comes from' })
    const now = () => panel.querySelector('.now-playing')!
    act(() => playback.set({ paperId: '2612.1', time: 1 }))
    expect(now()).toHaveTextContent('Cost grows as O(n2).')
    expect(now().querySelector('sup')).toHaveTextContent('2')
    act(() => playback.set({ paperId: '2612.1', time: 5 }))
    expect(now()).toHaveTextContent('We find 71% unused.')
    fireEvent.click(within(panel).getByText('Every word looks at every other.', { selector: 'button' }))
    expect(player().currentTime).toBe(0)
    expect(now()).toHaveTextContent('Abstract')
  })

  it('marks the video as AI-made and takes reports', async () => {
    const { find } = withVideo()
    open('/new')
    await screen.findByRole('feed')
    expect(within(active()).getByText(/AI-generated. May contain mistakes./)).toBeInTheDocument()
    await userEvent.click(within(active()).getByRole('button', { name: 'Report' }))
    expect(screen.getByRole('button', { name: 'Send report' })).toBeDisabled()
    await userEvent.click(screen.getByLabelText('It says something wrong about the paper'))
    await userEvent.type(screen.getByLabelText('Details, if you like'), 'Wrong number')
    await userEvent.click(screen.getByRole('button', { name: 'Send report' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(find('/api/papers/2612.1/report')[0]!.body).toEqual({ reason: 'wrong', details: 'Wrong number' })
  })
})

describe('when something is wrong', () => {
  it.each([[429, 'ScrollXiv is busy right now'], [503, 'ScrollXiv is busy right now'], [500, 'Something went wrong on our side'], ['offline', 'You are offline']])('%s', async (status, title) => {
    const api = mockApi({ ...standard(), '/api/feed/candidates': status })
    welcomed()
    open('/')
    expect(await screen.findByRole('alert')).toHaveTextContent(title)
    api.routes['/api/feed/candidates'] = standard()['/api/feed/candidates']
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('feed')).toBeInTheDocument()
  })
  it('explains empty lists and unknown pages', async () => {
    mockApi({ ...standard(), '/api/feed/new': { items: [], next_cursor: null } })
    open('/new')
    expect(await screen.findByText('Nothing here yet')).toBeInTheDocument()
    act(() => navigate('/nothing'))
    expect(screen.getByText('There is no page here')).toBeInTheDocument()
  })
})

describe('search', () => {
  const results = [paper('2612.1', { title: 'Robots one' }), paper('2612.2', { title: 'Robots two' }), paper('2612.3', { title: 'Robots three' })]
  const routes = () => ({ ...standard(), '/api/suggest': { items: [{ id: '2612.2', title: 'Robots two' }] }, '/api/search': { items: results, next_cursor: null, source: 'index' } })

  it('suggests after a pause, not on every key', async () => {
    const { find } = mockApi(routes())
    open('/search')
    await userEvent.type(screen.getByRole('combobox', { name: 'Search papers' }), 'robots', { delay: 20 })
    expect(await screen.findByRole('option', { name: 'Robots two' })).toBeInTheDocument()
    expect(find('/api/suggest').map((c) => c.path)).toEqual(['/api/suggest?q=robots'])
    await userEvent.keyboard('{ArrowDown}{Enter}')
    expect(location.pathname).toBe('/abs/2612.2')
  })

  it('opens the results as a feed at the tapped paper, and goes back', async () => {
    mockApi(routes())
    open('/search')
    await userEvent.type(screen.getByRole('combobox', { name: 'Search papers' }), 'robots{Enter}')
    await userEvent.click(await screen.findByRole('link', { name: /Robots two/ }))
    await screen.findByRole('feed')
    expect(active().dataset['paper']).toBe('2612.2')
    next()
    expect(active().dataset['paper']).toBe('2612.3')
    await userEvent.click(screen.getByRole('button', { name: 'Back' }))
    expect(await screen.findByRole('link', { name: /Robots one/ })).toBeInTheDocument()
  })

  it('sends the filters and sorting', async () => {
    const { calls } = mockApi(routes())
    open('/search?q=robots')
    await userEvent.click(screen.getByRole('button', { name: 'Has video' }))
    await userEvent.click(screen.getByRole('button', { name: 'Has code' }))
    await userEvent.selectOptions(screen.getByLabelText('Topic'), 'robotics')
    await userEvent.selectOptions(screen.getByLabelText('Date'), '7')
    await userEvent.selectOptions(screen.getByLabelText('Sort by'), 'new')
    await waitFor(() => {
      const last = new URL(calls.at(-1)!.path, 'http://x').searchParams
      expect(Object.fromEntries(last)).toEqual({ q: 'robots', topic: 'robotics', has_video: '1', has_code: '1', sort: 'new', since: expect.stringMatching(/^\d{4}-\d\d-\d\d$/) })
    })
  })

  it('goes straight to a pasted arXiv link', async () => {
    mockApi(routes())
    open('/search')
    await userEvent.type(screen.getByRole('combobox', { name: 'Search papers' }), 'https://arxiv.org/abs/1706.03762v7{Enter}')
    expect(location.pathname).toBe('/abs/1706.03762')
  })

  it('offers similar topics and arXiv when nothing is found', async () => {
    mockApi({ ...routes(), '/api/search': { items: [], next_cursor: null, source: 'index' } })
    open('/search?q=robot+speech')
    expect(await screen.findByText('No papers found')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Speech and audio' })).toHaveAttribute('href', '/search?topic=audio')
    expect(screen.getByRole('link', { name: 'Search on arXiv' })).toHaveAttribute('href', 'https://arxiv.org/search/?query=robot+speech&searchtype=all')
  })
})

describe('saved, paper page and settings', () => {
  it('saves on the device and shows it without a connection', async () => {
    mockApi({ ...standard(), '/api/papers': 'offline', '/api/papers/2612.1/react': 'offline' })
    open('/new')
    await screen.findByRole('feed')
    await userEvent.click(within(active()).getByRole('button', { name: /^Save/ }))
    act(() => navigate('/saved'))
    expect(screen.getByText('1 paper, kept on this device.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: /First new/ }))
    expect(active().dataset['paper']).toBe('2612.1')
    expect(JSON.parse(localStorage.getItem('scrollxiv.library')!).value.saved[0].title).toBe('First new')
  })

  it('refreshes saved papers, so a new video appears', async () => {
    library.set((l) => ({ ...l, saved: [{ ...paper('2612.1'), saved_at: 5 }] }))
    mockApi({ ...standard(), '/api/papers?ids=2612.1': { items: [paper('2612.1', { video: video('v') })], next_cursor: null } })
    open('/saved')
    expect(await screen.findByText('Has a video')).toBeInTheDocument()
    expect(library.get().saved[0]!.saved_at).toBe(5)
  })

  it('opens a paper link with its details, and similar papers below', async () => {
    mockApi({ ...standard(), '/api/papers/1706.03762': detail('1706.03762', { abstract: 'We use $x_i$ and \\textbf{more}.', similar: [paper('2612.9')] }) })
    open('/abs/1706.03762v7')
    const panel = await screen.findByRole('dialog', { name: 'Details' })
    expect(await within(panel).findByText('more')).toHaveProperty('tagName', 'STRONG')
    expect(active()).toHaveAttribute('aria-setsize', '2')
    await userEvent.click(within(panel).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('an unknown paper offers arXiv', async () => {
    mockApi({ ...standard(), '/api/papers/9999.99999': 404 })
    open('/abs/9999.99999')
    expect(await screen.findByRole('alert')).toHaveTextContent('We could not find that')
    expect(screen.getByRole('link', { name: 'Look on arXiv' })).toHaveAttribute('href', 'https://arxiv.org/abs/9999.99999')
  })

  it('resets the feed after asking, and keeps saved papers and topics', async () => {
    mockApi(standard())
    welcomed(['audio'])
    library.set((l) => ({ ...l, saved: [{ ...paper('a'), saved_at: 1 }] }))
    profile.set({ signals: [], seen: ['a'] })
    open('/settings')
    await userEvent.click(screen.getByRole('button', { name: 'Reset my feed' }))
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reset my feed' }))
    expect(profile.get()).toEqual(emptyProfile())
    expect(localStorage.getItem('scrollxiv.profile')).toBeNull()
    expect(library.get().saved).toHaveLength(1)
    expect(prefs.get().topics).toEqual(['audio'])
  })

  it('stops usage events when asked', async () => {
    const { find } = mockApi(standard())
    open('/settings')
    await userEvent.click(screen.getByRole('switch', { name: /Share anonymous activity/ }))
    act(() => navigate('/new'))
    await screen.findByRole('feed')
    await events.flush()
    expect(find('/api/events')).toEqual([])
  })
})

describe('review desk', () => {
  const review = {
    ...video('v1', { title: 'Heads can rest' }), paper_id: '2612.1', paper_title: 'Attention', timeline, scenes: [{ id: 's1', template: 'Grid', used_fallback: true }],
    storyboard: {}, model: 'glm', prompt_version: 'v3', created_at: '2026-12-24T00:00:00Z',
  }
  const job = { id: 'j', kind: 'make_video', paper_id: '2612.1', paper_title: 'Attention', priority: 1, status: 'failed', attempts: 3, error: 'Layout check failed', updated_at: '2026-12-24T00:00:00Z' }
  const signIn = async () => {
    const api = mockApi({
      '/api/admin/': (c: { headers: Record<string, string> }) => (c.headers['Authorization'] === 'Bearer secret' ? {} : 401),
      '/api/admin/review': (c: { headers: Record<string, string> }) => (c.headers['Authorization'] === 'Bearer secret' ? { items: [review] } : 401),
      '/api/admin/queue': { items: [job] },
      '/api/admin/reports': { items: [{ id: 7, paper_id: '2612.1', paper_title: 'Attention', reason: 'wrong', details: 'Bad number', created_at: '2026-12-24T00:00:00Z', resolved_at: null }] },
    })
    open('/admin')
    await userEvent.type(await screen.findByLabelText('Admin token'), 'secret')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await screen.findByRole('article', { name: 'Heads can rest' })
    return api
  }

  it('refuses a wrong token and does not keep it', async () => {
    mockApi({ '/api/admin/': 401 })
    open('/admin')
    await userEvent.type(await screen.findByLabelText('Admin token'), 'nope{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('That token is not right.')
    expect(sessionStorage.length).toBe(0)
  })

  it('shows narration with sources, and approves', async () => {
    const { find } = await signIn()
    expect(sessionStorage.getItem('scrollxiv.admin')).toBe('secret')
    expect(JSON.stringify(localStorage)).not.toContain('secret')
    expect(screen.getByText('We find 71% unused.')).toBeInTheDocument()
    expect(screen.getByText('Grid, used the simple fallback')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Approve and publish' }))
    expect(await screen.findByText('No videos are waiting for review.')).toBeInTheDocument()
    expect(find('/api/admin/videos/v-v1/approve')[0]).toMatchObject({ method: 'POST', headers: { Authorization: 'Bearer secret' } })
  })

  it('needs a note to reject or redo a scene', async () => {
    const { find } = await signIn()
    expect(screen.getByRole('button', { name: 'Reject' })).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Note'), 'Text overlaps')
    await userEvent.selectOptions(screen.getByLabelText('Scene to redo'), 's1')
    await userEvent.click(screen.getByRole('button', { name: 'Redo scene' }))
    expect(find('/api/admin/videos/v-v1/scenes/s1/redo')[0]!.body).toEqual({ note: 'Text overlaps' })
    await userEvent.type(screen.getByLabelText('Note'), 'No')
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }))
    expect(find('/api/admin/videos/v-v1/reject')[0]!.body).toEqual({ note: 'No' })
  })

  it('adds papers to the queue and resolves reports', async () => {
    const { find } = await signIn()
    await userEvent.click(screen.getByRole('button', { name: 'Queue' }))
    expect(await screen.findByText('Layout check failed')).toBeInTheDocument()
    const field = screen.getByLabelText('Make a video for')
    await userEvent.type(field, 'hello{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('not an arXiv id')
    await userEvent.clear(field)
    await userEvent.type(field, 'https://arxiv.org/abs/1706.03762{Enter}')
    await waitFor(() => expect(find('/api/admin/queue').find((c) => c.method === 'POST')!.body).toEqual({ paper_id: '1706.03762' }))
    await userEvent.click(screen.getByRole('button', { name: 'Reports' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Resolve' }))
    expect(find('/api/admin/reports/7/resolve')).toHaveLength(1)
  })
})
