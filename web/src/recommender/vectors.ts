export type Vector = Float32Array

/** Reads base64 int8 values into a unit vector. Returns null for missing, broken or all-zero data. */
export function decodeEmbedding(text: string | null | undefined): Vector | null {
  if (!text) return null
  let raw: string
  try {
    raw = atob(text)
  } catch {
    return null
  }
  const out = new Float32Array(raw.length)
  for (let i = 0; i < raw.length; i++) out[i] = (raw.charCodeAt(i) << 24) >> 24
  return normalize(out)
}

export function normalize(v: Vector): Vector | null {
  let sum = 0
  for (const x of v) sum += x * x
  if (sum < 1e-12) return null
  const length = Math.sqrt(sum)
  return v.map((x) => x / length)
}

export function dot(a: Vector, b: Vector): number {
  const n = Math.min(a.length, b.length)
  let sum = 0
  for (let i = 0; i < n; i++) sum += a[i]! * b[i]!
  return sum
}

export function weightedMean(vectors: Vector[], weights?: number[]): Vector | null {
  const first = vectors[0]
  if (!first) return null
  const out = new Float32Array(first.length)
  vectors.forEach((v, i) => {
    const w = weights?.[i] ?? 1
    for (let j = 0; j < out.length; j++) out[j]! += (v[j] ?? 0) * w
  })
  return out
}

/** Our model puts all papers close together. Removing what they share makes differences visible. */
export function center(v: Vector, mean: Vector | null): Vector | null {
  if (!mean || mean.length !== v.length) return v
  return normalize(v.map((x, i) => x - mean[i]!))
}
