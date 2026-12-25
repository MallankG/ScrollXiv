import type { CSSProperties, ReactNode } from 'react'

/**
 * One small drawing per topic, on a 400 x 300 canvas. Colours carry the same meaning as in the videos:
 * blue is the main thing, yellow is what it is compared with, red is a problem, green is a result, purple is maths.
 */
export type Rnd = () => number
type Color = 'blue' | 'yellow' | 'red' | 'green' | 'purple' | 'line'

const r = (n: number) => Math.round(n * 10) / 10
const between = (rnd: Rnd, low: number, high: number) => low + rnd() * (high - low)
const range = (n: number) => Array.from({ length: n }, (_, i) => i)
const step = (i: number) => ({ '--i': i }) as CSSProperties
const paint = (c: Color) => `var(--${c})`

type StrokeProps = { d: string; c?: Color; w?: number; o?: number; i?: number }
/** A line that draws itself when its card comes on screen. */
const Stroke = ({ d, c = 'blue', w = 2.5, o = 1, i = 0 }: StrokeProps) => (
  <path className="draw" d={d} pathLength={1} stroke={paint(c)} strokeWidth={w} opacity={o} style={step(i)} />
)
type DotProps = { x: number; y: number; s?: number; c?: Color; o?: number; i?: number; open?: boolean }
const Dot = ({ x, y, s = 5, c = 'blue', o = 1, i = 0, open = false }: DotProps) => (
  <circle
    className="pop" cx={r(x)} cy={r(y)} r={r(s)} opacity={o} style={step(i)}
    fill={open ? 'var(--bg)' : paint(c)} stroke={open ? paint(c) : undefined} strokeWidth={open ? 2.5 : undefined}
  />
)
type BoxProps = { x: number; y: number; w: number; h: number; c?: Color; o?: number; i?: number; round?: number }
const Box = ({ x, y, w, h, c = 'blue', o = 1, i = 0, round = 3 }: BoxProps) => (
  <rect className="pop" x={r(x)} y={r(y)} width={r(w)} height={r(h)} rx={round} fill={paint(c)} opacity={r(o * 10) / 10} style={step(i)} />
)
const curve = (points: [number, number][]) => `M${points.map(([x, y]) => `${r(x)} ${r(y)}`).join('L')}`

/** Words in a sentence, and how strongly one of them looks at the others. */
function attention(rnd: Rnd): ReactNode {
  const widths = range(8).map(() => between(rnd, 22, 50))
  const gap = 8
  const total = widths.reduce((a, b) => a + b + gap, -gap)
  let x = 200 - total / 2
  const words = widths.map((w) => {
    const word = { x, w, mid: x + w / 2 }
    x += w + gap
    return word
  })
  const from = 5 + Math.floor(rnd() * 3)
  const strongest = Math.floor(rnd() * (from - 1))
  return (
    <>
      {words.map((word, i) => {
        if (i === from) return null
        const span = Math.abs(words[from]!.mid - word.mid)
        const main = i === strongest
        return (
          <Stroke
            key={i} i={i} c={main ? 'yellow' : 'blue'} w={main ? 5 : between(rnd, 1.2, 3.2)} o={main ? 1 : 0.6}
            d={`M${r(words[from]!.mid)} 218C${r(words[from]!.mid)} ${r(212 - span * 0.75)} ${r(word.mid)} ${r(212 - span * 0.75)} ${r(word.mid)} 218`}
          />
        )
      })}
      {words.map((word, i) => (
        <Box key={i} x={word.x} y={226} w={word.w} h={20} round={5} i={i} c={i === strongest ? 'yellow' : i === from ? 'blue' : 'line'} />
      ))}
    </>
  )
}

/** Trying several lines of thought. One gets there. */
function searchTree(rnd: Rnd): ReactNode {
  const levels = [1, 3, 5, 6]
  const xs = levels.map((n, depth) => range(n).map((i) => 200 + (i - (n - 1) / 2) * [0, 118, 74, 62][depth]! + between(rnd, -9, 9)))
  const y = (depth: number) => 44 + depth * 70
  const goal = Math.floor(rnd() * 6)
  const parent = (depth: number, i: number) => Math.min(levels[depth - 1]! - 1, Math.floor((i * levels[depth - 1]!) / levels[depth]!))
  const path = [0, 0, 0, goal]
  for (let d = 3; d > 1; d--) path[d - 1] = parent(d, path[d]!)
  const parts: ReactNode[] = []
  for (let d = 1; d < 4; d++) {
    xs[d]!.forEach((x, i) => {
      const px = xs[d - 1]![parent(d, i)]!
      const on = path[d] === i
      parts.push(
        <Stroke key={`l${d}${i}`} i={d * 3} c={on ? 'green' : 'line'} w={on ? 4 : 2} d={`M${r(px)} ${y(d - 1)}C${r(px)} ${y(d) - 30} ${r(x)} ${y(d) - 40} ${r(x)} ${y(d)}`} />,
      )
    })
  }
  xs.forEach((row, d) =>
    row.forEach((x, i) => {
      const on = path[d] === i
      if (d === 3 && !on) {
        parts.push(<Stroke key={`x${i}`} i={11} c="red" w={2.5} d={`M${r(x - 5)} ${y(3) - 5}l10 10M${r(x + 5)} ${y(3) - 5}l-10 10`} />)
      } else parts.push(<Dot key={`d${d}${i}`} i={d * 3} x={x} y={y(d)} s={d === 0 ? 11 : on ? 9 : 6} c={on ? (d === 0 ? 'blue' : 'green') : 'line'} />)
    }),
  )
  return parts
}

/** One worker in the middle, tools around it, messages on the way. */
function agentLoop(rnd: Rnd): ReactNode {
  const n = 6
  const turn = rnd() * 6
  const nodes = range(n).map((i) => {
    const angle = turn + (i / n) * 2 * Math.PI
    const far = between(rnd, 0.85, 1.1)
    return { x: 200 + Math.cos(angle) * 142 * far, y: 150 + Math.sin(angle) * 98 * far }
  })
  const busy = Math.floor(rnd() * n)
  return (
    <>
      {nodes.map((p, i) => {
        const next = nodes[(i + 1) % n]!
        return <Stroke key={`r${i}`} c="line" w={2} i={i} d={`M${r(p.x)} ${r(p.y)}Q${r(200 + (p.x + next.x - 400) * 0.68)} ${r(150 + (p.y + next.y - 300) * 0.68)} ${r(next.x)} ${r(next.y)}`} />
      })}
      {nodes.map((p, i) => (
        <Stroke key={`s${i}`} i={i + 2} c={i === busy ? 'yellow' : 'blue'} w={i === busy ? 4 : 2} o={i === busy ? 1 : 0.6} d={`M200 150L${r(p.x)} ${r(p.y)}`} />
      ))}
      {nodes.map((p, i) => <Dot key={`m${i}`} i={8} s={3.5} c={i === busy ? 'yellow' : 'blue'} x={200 + (p.x - 200) * (0.35 + (i % 3) * 0.12)} y={150 + (p.y - 150) * (0.35 + (i % 3) * 0.12)} />)}
      {nodes.map((p, i) => <Dot key={i} i={i} x={p.x} y={p.y} s={i === busy ? 14 : 10} c={i === busy ? 'yellow' : 'line'} />)}
      <Dot x={200} y={150} s={25} />
      <Dot x={200} y={150} s={17} open />
    </>
  )
}

/** Pixels, and the thing found in them. */
function pixels(rnd: Rnd): ReactNode {
  const [cols, rows, size] = [16, 11, 22]
  const cx = between(rnd, 5, 11)
  const cy = between(rnd, 4, 7)
  const rx = between(rnd, 2.4, 3.6)
  const ry = between(rnd, 2, 3)
  const x0 = 200 - (cols * size) / 2
  const y0 = 150 - (rows * size) / 2
  const cells = range(cols * rows).map((i) => {
    const [x, y] = [i % cols, Math.floor(i / cols)]
    const far = Math.hypot((x + 0.5 - cx) / rx, (y + 0.5 - cy) / ry)
    const inside = far < 1
    return <Box key={i} i={Math.round(far * 3)} x={x0 + x * size + 1.5} y={y0 + y * size + 1.5} w={size - 3} h={size - 3} c={inside ? 'blue' : 'line'} o={inside ? between(rnd, 0.5, 1) : between(rnd, 0.1, 0.6)} />
  })
  const [l, t, w, h] = [x0 + (cx - rx) * size - 8, y0 + (cy - ry) * size - 8, rx * 2 * size + 16, ry * 2 * size + 16].map(r) as [number, number, number, number]
  const c = 20
  return (
    <>
      {cells}
      <Stroke c="yellow" w={4} i={9} d={`M${l} ${t + c}v${-c}h${c}M${l + w - c} ${t}h${c}v${c}M${l + w} ${t + h - c}v${c}h${-c}M${l + c} ${t + h}h${-c}v${-c}`} />
    </>
  )
}

/** Noise turning into a shape, one step at a time. */
function denoise(rnd: Rnd): ReactNode {
  const petals = 3 + Math.floor(rnd() * 4)
  const dots: ReactNode[] = []
  ;[1, 0.45, 0.14, 0].forEach((noise, k) => {
    const [cx, cy, size] = [58 + k * 95, 150, 34 + k * 3]
    for (const i of range(54)) {
      const a = (i / 54) * 2 * Math.PI
      const far = size * (0.72 + 0.28 * Math.cos(petals * a))
      const x = cx + Math.cos(a) * far * (1 - noise * 0.7) + (rnd() - 0.5) * 92 * noise
      const y = cy + Math.sin(a) * far * (1 - noise * 0.7) + (rnd() - 0.5) * 150 * noise
      dots.push(<Dot key={`${k}-${i}`} x={x} y={y} s={2.6} i={k * 3} c={k === 3 ? 'green' : 'blue'} o={k === 3 ? 1 : 0.55 + k * 0.15} />)
    }
  })
  return dots
}

/** A ring seen from a random side. */
function mesh(rnd: Rnd): ReactNode {
  const tilt = between(rnd, 0.6, 1.1)
  const spin = rnd() * Math.PI
  const [big, small] = [100, between(rnd, 34, 48)]
  const project = (u: number, v: number): [number, number] => {
    const x = (big + small * Math.cos(v)) * Math.cos(u)
    const y = (big + small * Math.cos(v)) * Math.sin(u)
    const z = small * Math.sin(v)
    const [y2, z2] = [y * Math.cos(tilt) - z * Math.sin(tilt), y * Math.sin(tilt) + z * Math.cos(tilt)]
    const depth = 520 / (520 - z2)
    const [px, py] = [x * depth, y2 * depth]
    const lean = (spin - Math.PI / 2) * 0.35
    return [200 + px * Math.cos(lean) - py * Math.sin(lean), 150 + px * Math.sin(lean) + py * Math.cos(lean)]
  }
  const loop = (at: (t: number) => [number, number], n: number) => `${curve(range(n).map((i) => at((i / n) * 2 * Math.PI)))}Z`
  return (
    <>
      {range(24).map((i) => <Stroke key={`v${i}`} i={i / 3} w={1.4} o={0.75} d={loop((v) => project((i / 24) * 2 * Math.PI, v), 20)} />)}
      {range(9).map((i) => <Stroke key={`u${i}`} i={i} w={i === 0 ? 3.5 : 1.4} c={i === 0 ? 'yellow' : 'purple'} o={i === 0 ? 1 : 0.7} d={loop((u) => project(u, (i / 9) * 2 * Math.PI), 56)} />)}
    </>
  )
}

/** An arm reaching for something, with the poses it went through. */
function arm(rnd: Rnd): ReactNode {
  const flip = rnd() < 0.5 ? 1 : -1
  const lengths = [92, 80, 58]
  const end = [between(rnd, -1.25, -1.05), between(rnd, -0.5, -0.25), between(rnd, 0.35, 0.7)]
  const pose = (t: number): [number, number][] => {
    const points: [number, number][] = [[200 - 95 * flip, 252]]
    lengths.forEach((length, i) => {
      const angle = end[i]! - (1 - t) * [0.55, 1.1, 1.5][i]!
      const [x, y] = points.at(-1)!
      points.push([x + Math.cos(angle) * length * flip, y + Math.sin(angle) * length])
    })
    return points
  }
  const now = pose(1)
  const hand = now.at(-1)!
  const base = now[0]!
  return (
    <>
      <Stroke c="line" w={3} d="M50 266H350" />
      {[0.1, 0.4, 0.7].map((t, i) => <Stroke key={t} i={i * 2} o={0.18 + i * 0.12} w={7} d={curve(pose(t))} />)}
      <Stroke c="yellow" w={2.5} i={3} d={curve(range(24).map((i) => pose(i / 23).at(-1)!))} />
      <Stroke w={11} i={6} d={curve(now)} />
      <Box x={base[0] - 24} y={252} w={48} h={14} c="line" />
      {now.slice(0, 3).map(([x, y], i) => <Dot key={i} x={x} y={y} s={10} open i={6} />)}
      <Dot x={hand[0]} y={hand[1]} s={13} c="yellow" i={9} />
    </>
  )
}

/** Reward going up with practice, next to one that does not. */
function learning(rnd: Rnd): ReactNode {
  const line = (top: number, speed: number, shake: number) => {
    let wobble = 0
    return range(60).map((i): [number, number] => {
      wobble = wobble * 0.7 + (rnd() - 0.5) * shake
      return [52 + i * 5.2, 246 - top * (1 - Math.exp(-i / speed)) - wobble]
    })
  }
  const ours = line(between(rnd, 165, 190), between(rnd, 11, 18), 22)
  const other = line(between(rnd, 70, 105), between(rnd, 16, 26), 18)
  const band = [...ours.map(([x, y], i): [number, number] => [x, y - 24 + i * 0.2]), ...ours.map(([x, y], i): [number, number] => [x, y + 24 - i * 0.2]).reverse()]
  return (
    <>
      <Stroke c="line" w={2.5} d="M46 40V254H364" />
      <path className="pop" d={`${curve(band)}Z`} fill="var(--blue)" opacity={0.16} style={step(5)} />
      <Stroke c="yellow" w={3} i={2} d={curve(other)} />
      <Stroke w={4} i={2} d={curve(ours)} />
      <Dot x={ours.at(-1)![0]} y={ours.at(-1)![1]} s={8} c="green" i={10} />
    </>
  )
}

/** A sound wave with one part picked out. */
function wave(rnd: Rnd): ReactNode {
  const bumps = range(4).map(() => ({ at: between(rnd, 0.1, 0.9), wide: between(rnd, 0.05, 0.14), tall: between(rnd, 50, 115) }))
  const from = 10 + Math.floor(rnd() * 18)
  const loud = range(48).map((i) => bumps.reduce((sum, b) => sum + b.tall * Math.exp(-((((i / 47) - b.at) / b.wide) ** 2)), 0) * between(rnd, 0.45, 1))
  const scale = 118 / Math.max(...loud)
  return loud.map((level, i) => {
    const height = 5 + level * scale
    const on = i >= from && i < from + 9
    return <Box key={i} i={i / 5} x={28 + i * 7.2} y={150 - height} w={4.2} h={height * 2} round={2} c={on ? 'yellow' : 'blue'} o={on ? 1 : 0.8} />
  })
}

/** A big table of numbers written as two thin ones. */
function factors(rnd: Rnd): ReactNode {
  const size = 19
  const grid = (cols: number, rows: number, x0: number, y0: number, c: Color, i0: number, key: string) =>
    range(cols * rows).map((i) => (
      <Box key={`${key}${i}`} i={i0 + (i % cols) / 3} x={x0 + (i % cols) * size} y={y0 + Math.floor(i / cols) * size} w={size - 3} h={size - 3} c={c} o={between(rnd, 0.2, 1)} />
    ))
  return (
    <>
      {grid(8, 8, 24, 74, 'line', 0, 'a')}
      <Stroke c="purple" w={3.5} i={4} d="M190 143c5-7 11-7 16 0s11 7 16 0M190 157c5-7 11-7 16 0s11 7 16 0" />
      {grid(2, 8, 236, 74, 'blue', 5, 'b')}
      {grid(5, 2, 284, 74, 'yellow', 7, 'c')}
    </>
  )
}

/** Safe on one side, unsafe on the other, and one that slipped through. */
function boundary(rnd: Rnd): ReactNode {
  const [bend, height, shift] = [between(rnd, 25, 48), between(rnd, -30, 30), rnd() * 6]
  const edge = (y: number) => 200 + Math.sin(y / 48 + shift) * bend + height * (y / 150 - 1)
  const dots: ReactNode[] = []
  let tries = 0
  const placed: [number, number][] = []
  while (placed.length < 46 && tries++ < 900) {
    const [x, y] = [between(rnd, 34, 366), between(rnd, 28, 272)]
    if (Math.abs(x - edge(y)) < 20 || placed.some(([a, b]) => Math.hypot(a - x, b - y) < 23)) continue
    placed.push([x, y])
    const safe = x < edge(y)
    dots.push(<Dot key={tries} x={x} y={y} s={6} i={placed.length / 6} c={safe ? 'blue' : 'red'} o={0.9} />)
  }
  const y = between(rnd, 100, 200)
  const x = edge(y)
  return (
    <>
      {dots}
      <Stroke c="line" w={4} d={curve(range(31).map((i): [number, number] => [edge(i * 10), i * 10]))} />
      <Stroke c="red" w={3} i={8} d={`M${r(x + 34)} ${r(y)}H${r(x - 24)}m11-9l-11 9l11 9`} />
    </>
  )
}

/** Two scores per test, with the better one leading. */
function scores(rnd: Rnd): ReactNode {
  return range(7).map((i) => {
    const y = 48 + i * 34
    const low = between(rnd, 80, 190)
    const high = low + between(rnd, 40, 150)
    return (
      <g key={i}>
        <Stroke c="line" w={1.5} i={i / 2} d={`M40 ${y}H360`} />
        <Stroke w={5} o={0.55} i={i + 1} d={`M${r(low)} ${y}H${r(high)}`} />
        <Dot x={low} y={y} s={7.5} c="yellow" i={i + 1} />
        <Dot x={high} y={y} s={7.5} i={i + 3} />
      </g>
    )
  })
}

/** A molecule of joined rings. */
function molecule(rnd: Rnd): ReactNode {
  const side = 46
  const wide = side * Math.sqrt(3)
  const rings: [number, number][] = [[0, 0]]
  const steps: [number, number][] = [[wide, 0], [wide / 2, side * 1.5], [wide / 2, -side * 1.5]]
  while (rings.length < 3) {
    const [x, y] = rings.at(-1)!
    const [dx, dy] = steps[Math.floor(rnd() * 3)]!
    if (Math.abs(y + dy) < side * 1.6) rings.push([x + dx, y + dy])
  }
  const mid = (axis: 0 | 1) => (Math.min(...rings.map((p) => p[axis])) + Math.max(...rings.map((p) => p[axis]))) / 2
  const at = rings.map(([x, y]): [number, number] => [x - mid(0) + 200, y - mid(1) + 150])
  const corner = ([x, y]: [number, number], k: number, size = side): [number, number] => [x + size * Math.sin((k * Math.PI) / 3), y - size * Math.cos((k * Math.PI) / 3)]
  const isCorner = (p: [number, number]) => at.some((ring) => range(6).some((k) => Math.hypot(corner(ring, k)[0] - p[0], corner(ring, k)[1] - p[1]) < 4))
  const tails = at.flatMap((ring) => range(6).map((k) => ({ from: corner(ring, k), to: corner(ring, k, side * 1.95) })))
    .filter(({ from, to }) => !at.some((c) => Math.hypot(c[0] - to[0], c[1] - to[1]) < side * 1.3) && !isCorner(to) && at.filter((c) => Math.hypot(c[0] - from[0], c[1] - from[1]) < side * 1.1).length === 1)
    .filter(() => rnd() < 0.5)
  const colors: Color[] = ['red', 'yellow', 'green', 'purple']
  return (
    <>
      {at.map((ring, i) => <Stroke key={i} i={i * 2} w={3.5} d={`${curve(range(6).map((k) => corner(ring, k)))}Z`} />)}
      {at.map((ring, i) => <Stroke key={`in${i}`} i={i * 2 + 3} w={2.5} o={0.6} d={[0, 2, 4].map((k) => curve([corner(ring, k + 0.14, side * 0.76), corner(ring, k + 0.86, side * 0.76)])).join('')} />)}
      {tails.map(({ from, to }, i) => <Stroke key={`t${i}`} i={7} w={3.5} d={curve([from, to])} />)}
      {tails.map(({ to }, i) => <Dot key={`a${i}`} i={8} x={to[0]} y={to[1]} s={11} c={colors[i % 4]} />)}
      {at.flatMap((ring, n) => range(6).map((k) => <Dot key={`c${n}${k}`} i={4} x={corner(ring, k)[0]} y={corner(ring, k)[1]} s={5} />))}
    </>
  )
}

/** Walking downhill to the lowest point. */
function descent(rnd: Rnd): ReactNode {
  const tilt = between(rnd, -35, 35)
  const angle = (tilt * Math.PI) / 180
  const [cx, cy] = [between(rnd, 180, 220), 150]
  const side = rnd() < 0.5 ? 1 : -1
  let [u, v] = [150 * side, 62]
  const walk: [number, number][] = []
  for (let i = 0; i < 13; i++) {
    walk.push([cx + u * Math.cos(angle) - v * Math.sin(angle), cy + u * Math.sin(angle) + v * Math.cos(angle)])
    u *= 0.74
    v *= -0.76
  }
  return (
    <>
      {range(8).map((i) => {
        const s = (i + 1) * 23
        return (
          <g key={i} transform={`rotate(${r(tilt)} ${r(cx)} ${cy})`}>
            <Stroke c="purple" w={2} o={1 - i * 0.1} i={i / 2} d={`M${r(cx - s)} ${cy}a${s} ${r(s * 0.52)} 0 1 1 ${s * 2} 0a${s} ${r(s * 0.52)} 0 1 1 ${-s * 2} 0`} />
          </g>
        )
      })}
      <Stroke c="yellow" w={3} i={5} d={curve(walk)} />
      {walk.slice(0, 7).map(([x, y], i) => <Dot key={i} x={x} y={y} s={5} c="yellow" i={5 + i / 2} />)}
      <Dot x={cx} y={cy} s={9} c="green" i={11} />
    </>
  )
}

export const drawings: Record<string, (rnd: Rnd) => ReactNode> = {
  'language-models': attention,
  reasoning: searchTree,
  agents: agentLoop,
  vision: pixels,
  'generative-media': denoise,
  '3d': mesh,
  robotics: arm,
  'reinforcement-learning': learning,
  audio: wave,
  efficiency: factors,
  safety: boundary,
  evaluation: scores,
  science: molecule,
  theory: descent,
}
