import type { Candidate, Paper, PaperDetail, TimelineEntry, Video } from '../src/types.ts'

/** Made-up papers. Titles, people and numbers are invented for tests. */
const RAW: [title: string, topics: string[], summary: string][] = [
  ['Most Attention Heads Can Be Switched Off After Reading the Prompt', ['language-models', 'efficiency'], 'A small gate decides which heads keep working once the prompt is read. Answers stay the same while memory for long chats drops by about half.'],
  ['Robots That Learn to Fold Cloth From a Single Human Video', ['robotics', 'vision'], 'One phone recording is turned into hand paths, then practiced in simulation. The robot folds shirts it has never seen in 8 of 10 tries.'],
  ['Checking Your Work: Small Verifiers Beat Longer Chains of Thought', ['reasoning', 'evaluation'], 'Instead of thinking longer, the model writes several short answers and a tiny checker picks one. It solves more maths problems for the same cost.'],
  ['Gaussian Splatting From Four Photos', ['3d', 'vision'], 'A room can be rebuilt in 3D from four ordinary photos by filling unseen corners with a learned guess, then correcting it.'],
  ['A Speech Model That Keeps Listening While It Talks', ['audio'], 'Two streams run side by side, so you can interrupt the assistant in the middle of a sentence and it reacts within a fifth of a second.'],
  ['When Agents Share a Notebook: Fewer Messages, Better Plans', ['agents', 'language-models'], 'Groups of agents do better when they edit one shared page than when they chat. The page also shows people what went wrong.'],
  ['Predicting Protein Shapes That Move', ['science'], 'Most tools predict one still shape. This one predicts the few shapes a protein switches between, and matches lab movies for 31 of 40 proteins.'],
  ['Why Warmup Works: A Simple Account of Early Training', ['theory'], 'Large first steps push the network into a steep valley it never leaves. A closed formula tells how long to warm up.'],
  ['Image Models Copy Their Training Data More When Captions Repeat', ['generative-media', 'safety'], 'Repeated captions, not repeated pictures, explain most copying. Rewriting captions cuts exact copies by a factor of nine.'],
  ['Learning From One Reward a Day', ['reinforcement-learning'], 'A model of the world fills the long gaps between rewards, so learning works even when feedback comes once per thousand steps.'],
  ['Hidden Instructions in Web Pages: A Test Bed for Browsing Agents', ['safety', 'agents'], 'A set of 600 pages with traps shows that most browsing agents follow text they should ignore. Marking the source of each word helps most.'],
  ['The Same Benchmark, Three Different Winners', ['evaluation'], 'Small changes in the prompt reorder the leaderboard. The authors suggest reporting a range instead of a single score.'],
  ['Three-Bit Weights Without Losing Rare Words', ['efficiency', 'language-models'], 'Shrinking a model hurts rare words first. Keeping a small table of exact values for them brings accuracy back.'],
  ['Seeing Through Fog With Ordinary Cameras', ['vision'], 'Two frames taken a moment apart are enough to separate moving fog from still objects.'],
]
const AUTHORS = ['Mira Okafor', 'Jonas Lindqvist', 'Priya Raman', 'Tomás Herrera', 'Wen Li', 'Sana Haddad']
const day = 86_400_000

export const video = (id: string, paper: string): Video => ({
  id, url: `/media/${id}.mp4`, thumbnail: `/media/${id}.jpg`, captions: `/media/${id}.vtt`, title: paper,
  takeaway: 'After the prompt is read, most heads only cost memory. A gate can turn them off.',
  duration: 12, width: 360, height: 640, published_at: new Date(Date.now() - day / 2).toISOString(),
})

export const papers: Paper[] = Array.from({ length: 56 }, (_, i) => {
  const [title, topics, summary] = RAW[i % RAW.length]!
  const round = Math.floor(i / RAW.length)
  const id = `2612.${String(10001 + i)}`
  const votes = i % 5 === 4 ? 0 : Math.round(180 / (1 + i * 0.4))
  const name = round ? `${title}, Part ${round + 1}` : title
  return {
    id, title: name, authors: AUTHORS.slice(i % 3, (i % 3) + 1 + (i % 4)), summary, topics,
    code_url: i % 3 === 0 ? 'https://github.com/example/code' : null,
    published_at: new Date(Date.now() - (i % 9) * 0.6 * day - 5 * 3_600_000).toISOString(),
    featured_at: null, votes, comments: i % 7, stars: i * 11, stars_gained: i % 3 === 0 ? 900 - i * 12 : 0,
    likes: 40 - (i % 40), saves: i % 12, requests: i % 6, hot: 10 / (1 + i),
    reason: votes ? `${votes} votes${i % 3 === 0 ? `, ${900 - i * 12} new stars this week` : ''}` : 'Early pick: close to topics now rising',
    video: i === 0 || i === 1 || i === 5 ? video(`clip${i}`, name.length > 48 ? 'Most attention heads can rest' : name) : null,
  }
})

export const candidates: Candidate[] = papers.map((p, i) => ({ ...p, embedding: null, quality: (i % 10) / 10 }))

export const timeline: TimelineEntry[] = [
  { beat: 's1.b1', scene: 's1', start: 0, end: 3, say: 'Every word looks at every other word.', sources: [{ id: 'abs.p1', section: 'Abstract', text: 'Attention cost grows as $O(n^2)$ with prompt length $n$, because every token attends to all others.' }] },
  { beat: 's2.b1', scene: 's2', start: 3, end: 7, say: 'Most of those looks are wasted.', sources: [{ id: 's3.p2', section: '3 What heads do after the prompt', text: 'We find that 71% of heads place more than 95% of their weight on the first token.' }] },
  { beat: 's2.b2', scene: 's2', start: 7, end: 12, say: 'This paper keeps only the ones that matter.', sources: [] },
]

export const detail = (p: Paper): PaperDetail => ({
  ...p,
  abstract: `${p.summary} We prove the cost falls from $O(n^2)$ to $O(k \\log n)$, where $k \\ll n$ is the number of \\emph{active} heads, and test it with $\\alpha = 10^{-3}$ on seven tasks.`,
  license: 'CC-BY-4.0',
  arxiv_url: `https://arxiv.org/abs/${p.id}`,
  timeline: p.video ? timeline : [],
  similar: papers.filter((o) => o.id !== p.id && o.topics.some((t) => p.topics.includes(t))).slice(0, 4),
})

export const review = {
  ...video('clip0', 'Most attention heads can rest'), id: 'review-1', paper_id: papers[0]!.id, paper_title: papers[0]!.title, status: 'needs_review',
  timeline, scenes: [{ id: 's1', template: 'AttentionGrid', attempts: 1 }, { id: 's2', template: 'BarCompare', attempts: 3, used_fallback: true }],
  storyboard: { one_idea: 'Heads can rest' }, model: 'glm-5.4', prompt_version: 'v3', review_note: null, created_at: new Date(Date.now() - 3_600_000).toISOString(),
}
