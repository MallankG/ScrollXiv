import { env } from 'cloudflare:workers'
import { afterEach, describe, expect, it } from 'vitest'
import { addPapers, addVideo, ADMIN, hfPaper, hoursAgo, json, mockHuggingFace, paper, post, publishVideo, refreshNow, videoBody, WORKER } from './helpers.ts'

const A = '2601.00001'
const B = '2601.00002'
const C = '2601.00003'

const statuses = async () =>
  Object.fromEntries((await env.DB.prepare('SELECT id, status FROM videos').all<{ id: string; status: string }>()).results.map((v) => [v.id, v.status]))
const queue = (paper_id: string) => post('/api/admin/queue', { paper_id }, ADMIN)
const claim = async (worker = 'mac', lease_seconds = 600) => (await post('/api/worker/jobs/claim', { worker, lease_seconds }, WORKER)).body.job
const expireLeases = () => env.DB.prepare(`UPDATE jobs SET locked_until = ? WHERE status = 'running'`).bind(hoursAgo(1)).run()
const jobRow = (id: string) => env.DB.prepare('SELECT * FROM jobs WHERE id = ?').bind(id).first()

afterEach(() => {
  ;(env as { AUTO_PUBLISH: string }).AUTO_PUBLISH = 'false'
})

describe('new videos', () => {
  it('wait for review, with everything the reviewer needs', async () => {
    await addPapers(paper(A))
    const video = await addVideo(A)
    expect((await json(`/api/papers/${A}`)).body.video).toBeNull()
    const { body } = await json('/api/admin/review', { headers: ADMIN })
    expect(body.items).toHaveLength(1)
    expect(body.items[0]).toMatchObject({
      id: video.id,
      url: `/media/${video.video_key}`,
      thumbnail: `/media/${video.thumbnail_key}`,
      captions: `/media/${video.captions_key}`,
      paper_id: A,
      paper_title: `Paper ${A}`,
      storyboard: video.storyboard,
      scenes: video.scenes,
      timeline: [{ beat: 's1.b1' }],
      model: 'test-model',
      prompt_version: 'v1',
    })
  })

  it('go live at once when AUTO_PUBLISH is on', async () => {
    ;(env as { AUTO_PUBLISH: string }).AUTO_PUBLISH = 'true'
    await addPapers(paper(A))
    const first = await addVideo(A)
    const second = await addVideo(A)
    expect(await statuses()).toEqual({ [first.id]: 'replaced', [second.id]: 'published' })
    expect((await json(`/api/papers/${A}`)).body.video.id).toBe(second.id)
  })

  it('are created once when sent twice', async () => {
    await addPapers(paper(A))
    const body = await videoBody(A)
    const replies = await Promise.all([1, 2, 3].map(() => post('/api/worker/videos', body, WORKER)))
    expect(replies.map((r) => r.status).sort()).toEqual([200, 200, 201])
    expect(new Set(replies.map((r) => r.body.id)).size).toBe(1)
  })

  it('finish their job, even after the lease ran out', async () => {
    await addPapers(paper(A))
    await queue(A)
    const job = await claim()
    await expireLeases()
    await addVideo(A, { job_id: job.id, worker: 'mac' })
    expect((await jobRow(job.id))?.status).toBe('done')
    expect(await claim()).toBeNull()
  })

  it('are refused without files, paper, job or valid fields', async () => {
    await addPapers(paper(A), paper(B))
    const good = await videoBody(A)
    const send = (change: object) => post('/api/worker/videos', { ...good, ...change }, WORKER)
    expect((await send({ video_key: `${'9'.repeat(32)}.mp4` })).body.error.code).toBe('missing_media')
    expect((await send({ paper_id: '2601.77777' })).status).toBe(404)
    expect((await send({ job_id: 'nope' })).body.error.code).toBe('bad_job')
    await queue(B)
    expect((await send({ job_id: (await claim()).id })).body.error.code).toBe('bad_job') // a job for another paper
    for (const change of [
      { video_key: good.thumbnail_key }, { video_key: '../x.mp4' }, { duration: 0 }, { width: 1.5 }, { storyboard: 'text' }, { storyboard: [] },
      { timeline: [{ beat: 's1.b1' }] }, { title: '' }, { scenes: null },
    ]) {
      expect((await send(change)).status, JSON.stringify(change)).toBe(400)
    }
    expect((await send({ storyboard: { text: 'x'.repeat(1_600_000) } })).status).toBe(413)
    expect(await statuses()).toEqual({})
  })
})

describe('review', () => {
  it('approving replaces the older video and keeps its row', async () => {
    await addPapers(paper(A))
    const first = await publishVideo(A)
    const second = await addVideo(A)
    expect((await json(`/api/papers/${A}`)).body.video.id).toBe(first.id)
    const { body } = await post(`/api/admin/videos/${second.id}/approve`, {}, ADMIN)
    expect(body).toEqual({ id: second.id, paper_id: A, status: 'published' })
    expect(await statuses()).toEqual({ [first.id]: 'replaced', [second.id]: 'published' })
    expect((await json('/api/feed/videos')).body.items.map((p: { video: { id: string } }) => p.video.id)).toEqual([second.id])
  })

  it('approving twice changes nothing, and two at once leave one published', async () => {
    await addPapers(paper(A))
    const first = await addVideo(A)
    const second = await addVideo(A)
    await Promise.all([first, second, first].map((v) => post(`/api/admin/videos/${v.id}/approve`, {}, ADMIN)))
    const published = Object.entries(await statuses()).filter(([, status]) => status === 'published')
    expect(published).toHaveLength(1)
    expect((await json(`/api/papers/${A}`)).body.video.id).toBe(published[0]?.[0])
  })

  it('rejects with a note, and a rejected video cannot be approved', async () => {
    await addPapers(paper(A))
    const video = await addVideo(A)
    expect((await post(`/api/admin/videos/${video.id}/reject`, { note: 'Text overlaps' }, ADMIN)).body.status).toBe('rejected')
    expect((await env.DB.prepare('SELECT review_note FROM videos').first())?.review_note).toBe('Text overlaps')
    const { status, body } = await post(`/api/admin/videos/${video.id}/approve`, {}, ADMIN)
    expect(status).toBe(409)
    expect(body.error.code).toBe('not_waiting')
    expect((await json(`/api/papers/${A}`)).body.video).toBeNull()
  })

  it('cannot reject a replaced video, and unknown videos are not found', async () => {
    await addPapers(paper(A))
    const old = await publishVideo(A)
    await publishVideo(A)
    expect((await post(`/api/admin/videos/${old.id}/reject`, { note: '' }, ADMIN)).status).toBe(409)
    for (const action of ['approve', 'reject', 'scenes/s1/redo']) expect((await post(`/api/admin/videos/nope/${action}`, {}, ADMIN)).status).toBe(404)
  })

  it('redoing a scene makes a job with the storyboard, one at a time per paper', async () => {
    await addPapers(paper(A))
    const video = await addVideo(A)
    const redo = (scene: string) => post(`/api/admin/videos/${video.id}/scenes/${scene}/redo`, { note: 'Bigger text' }, ADMIN)
    expect((await redo('s9')).status).toBe(404)
    expect((await redo('s2')).status).toBe(201)
    expect((await redo('s1')).body.error.code).toBe('already_queued')
    const job = await claim()
    expect(job).toMatchObject({ kind: 'redo_scene', paper_id: A, payload: { video_id: video.id, scene: 's2', note: 'Bigger text', storyboard: video.storyboard } })
  })
})

describe('jobs', () => {
  it('go to one worker each when many ask at once', async () => {
    await addPapers(paper(A), paper(B), paper(C))
    for (const id of [A, B, C]) await queue(id)
    const jobs = await Promise.all(Array.from({ length: 10 }, (_, i) => claim(`worker-${i}`)))
    const got = jobs.filter(Boolean)
    expect(got).toHaveLength(3)
    expect(new Set(got.map((j) => j.id)).size).toBe(3)
  })

  it('come in order of priority', async () => {
    await addPapers(paper(A, { votes: 50 }), paper(B))
    await refreshNow() // queues the paper with votes
    await queue(B)
    expect((await claim()).paper_id).toBe(B)
    expect(await claim()).toMatchObject({ paper_id: A, kind: 'make_video', payload: {}, attempts: 1 })
    expect(await claim()).toBeNull()
  })

  it('can be claimed again after the lease ends, three times in total', async () => {
    await addPapers(paper(A))
    await queue(A)
    const first = await claim('one')
    expect(await claim('two')).toBeNull()
    await expireLeases()
    expect(await claim('two')).toMatchObject({ id: first.id, attempts: 2 })
    expect((await post(`/api/worker/jobs/${first.id}/heartbeat`, { worker: 'one', lease_seconds: 60 }, WORKER)).body.error.code).toBe('lease_lost')
    await expireLeases()
    expect((await claim('three')).attempts).toBe(3)
    await expireLeases()
    expect(await claim('four')).toBeNull()
    expect(await jobRow(first.id)).toMatchObject({ status: 'failed', error: 'The worker stopped responding' })
  })

  it('stay with a worker that keeps saying it is busy', async () => {
    await addPapers(paper(A))
    await queue(A)
    const job = await claim('mac', 10)
    const { body } = await post(`/api/worker/jobs/${job.id}/heartbeat`, { worker: 'mac', lease_seconds: 3600 }, WORKER)
    expect(Date.parse(body.locked_until) - Date.now()).toBeGreaterThan(3500_000)
    expect((await post('/api/worker/jobs/nope/heartbeat', { worker: 'mac', lease_seconds: 60 }, WORKER)).status).toBe(404)
  })

  it('fail for good after three real failures', async () => {
    await addPapers(paper(A))
    await queue(A)
    const fail = (id: string) => post(`/api/worker/jobs/${id}/fail`, { worker: 'mac', error: 'Render crashed' }, WORKER)
    for (const expected of ['queued', 'queued', 'failed']) expect((await fail((await claim()).id)).body.status).toBe(expected)
    expect(await claim()).toBeNull()
    const { body } = await json('/api/admin/queue', { headers: ADMIN })
    expect(body.items[0]).toMatchObject({ status: 'failed', error: 'Render crashed', attempts: 3, paper_title: `Paper ${A}` })
    expect((await fail(body.items[0].id)).status).toBe(409)
    expect((await queue(A)).status).toBe(201) // an admin may try again
    expect((await claim()).attempts).toBe(1)
  })

  it('fail at once when only a person can help', async () => {
    await addPapers(paper(A))
    await queue(A)
    const job = await claim()
    const { body } = await post(`/api/worker/jobs/${job.id}/fail`,
      { worker: 'mac', error: 'Unproven claim', permanent: true, retry_at: hoursAgo(-2) }, WORKER)
    expect(body).toEqual({ status: 'failed', attempts: 1 })
    expect(await claim()).toBeNull()
  })

  it('wait until retry_at without counting the attempt', async () => {
    await addPapers(paper(A))
    await queue(A)
    const job = await claim()
    const { body } = await post(`/api/worker/jobs/${job.id}/fail`, { worker: 'mac', error: 'Model limit', retry_at: hoursAgo(-2) }, WORKER)
    expect(body).toEqual({ status: 'queued', attempts: 0 })
    expect(await claim()).toBeNull()
    await env.DB.prepare('UPDATE jobs SET run_after = ?').bind(hoursAgo(0.1)).run()
    expect((await claim()).attempts).toBe(1)
    expect((await post(`/api/worker/jobs/${job.id}/fail`, { worker: 'other', error: 'x' }, WORKER)).status).toBe(409)
    expect((await post(`/api/worker/jobs/${job.id}/fail`, { worker: 'mac', error: 'x', retry_at: 'soon' }, WORKER)).status).toBe(400)
  })

  it('refuse bad claims', async () => {
    for (const body of [{}, { worker: '' }, { worker: 'mac', lease_seconds: 1 }, { worker: 'mac', lease_seconds: 1e9 }]) {
      expect((await post('/api/worker/jobs/claim', body, WORKER)).status).toBe(400)
    }
  })

  it('are not doubled when an admin queues a paper twice, and unknown papers are looked up', async () => {
    mockHuggingFace((url) => (url.pathname.endsWith(A) ? hfPaper(A) : new Response('{}', { status: 404 })))
    const first = await queue(A)
    const second = await queue(A)
    expect(second.body.job.id).toBe(first.body.job.id)
    expect((await queue(B)).status).toBe(404)
    expect((await queue('nonsense')).status).toBe(400)
    mockHuggingFace(() => new Response('', { status: 500 }))
    expect((await queue(C)).status).toBe(503)
  })
})
