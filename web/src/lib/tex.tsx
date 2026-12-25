import { Fragment, type ReactNode } from 'react'

/**
 * Reads the simple LaTeX found in arXiv abstracts into a small tree. The tree is shown as React elements
 * (which escape all text) or as plain text. Anything unknown stays readable as words.
 */
type Node = string | { style: 'sub' | 'sup' | 'strong' | 'em' | 'code'; children: Node[] }

const SYMBOLS: Record<string, string> = Object.fromEntries(
  `alpha α beta β gamma γ delta δ epsilon ε varepsilon ε zeta ζ eta η theta θ vartheta ϑ iota ι kappa κ lambda λ mu μ nu ν xi ξ
   pi π rho ρ sigma σ tau τ upsilon υ phi φ varphi φ chi χ psi ψ omega ω Gamma Γ Delta Δ Theta Θ Lambda Λ Xi Ξ Pi Π Sigma Σ Phi Φ
   Psi Ψ Omega Ω times × cdot · pm ± mp ∓ div ÷ ast ∗ star ⋆ circ ∘ leq ≤ le ≤ geq ≥ ge ≥ ll ≪ gg ≫ neq ≠ ne ≠ approx ≈ sim ~ simeq ≃
   equiv ≡ propto ∝ infty ∞ to → rightarrow → Rightarrow ⇒ leftarrow ← leftrightarrow ↔ mapsto ↦ uparrow ↑ downarrow ↓ in ∈ notin ∉ subset ⊂
   subseteq ⊆ cup ∪ cap ∩ emptyset ∅ forall ∀ exists ∃ nabla ∇ partial ∂ sum ∑ prod ∏ int ∫ ell ℓ hbar ℏ ldots … cdots ⋯ dots …
   langle ⟨ rangle ⟩ lceil ⌈ rceil ⌉ lfloor ⌊ rfloor ⌋ mid | vert | Vert ‖ | ‖ perp ⊥ parallel ∥ oplus ⊕ otimes ⊗ odot ⊙ dagger † prime ′
   wedge ∧ vee ∨ neg ¬ degree ° checkmark ✓ S § ss ß o ø O Ø ae æ aa å l ł textemdash — textendash –`
    .trim().split(/\s+/).reduce<[string, string][]>((all, part, i, parts) => (i % 2 ? [...all, [parts[i - 1]!, part]] : all), []),
)
const RELATIONS = new Set('≤≥≪≫≠≈~≃≡∝→⇒←↔↦∈∉⊂⊆×±∪∩')
const SPACES: Record<string, string> = { ',': ' ', ';': ' ', ':': ' ', ' ': ' ', '!': '', quad: ' ', qquad: ' ', '\\': ' ', newline: ' ' }
const HIDDEN = new Set(['left', 'right', 'big', 'Big', 'bigg', 'Bigg', 'bigl', 'bigr', 'displaystyle', 'textstyle', 'limits', 'nolimits', 'noindent', 'xspace', 'it', 'bf', 'em', 'rm', 'tt'])
const HIDDEN_WITH_ARGUMENT = new Set(['cite', 'citep', 'citet', 'label', 'footnote', 'vspace', 'hspace', 'ref'])
const STYLES: Record<string, 'strong' | 'em' | 'code'> = { textbf: 'strong', mathbf: 'strong', boldsymbol: 'strong', bm: 'strong', emph: 'em', textit: 'em', texttt: 'code' }
const ACCENTS: Record<string, string> = {
  hat: '\u0302', widehat: '\u0302', bar: '\u0304', overline: '\u0304', tilde: '\u0303', widetilde: '\u0303', dot: '\u0307', vec: '\u20d7',
  "'": '\u0301', '`': '\u0300', '^': '\u0302', '"': '\u0308', '~': '\u0303', c: '\u0327', v: '\u030c',
}
const DOUBLE: Record<string, string> = { R: 'ℝ', N: 'ℕ', Z: 'ℤ', Q: 'ℚ', C: 'ℂ', E: '𝔼', P: 'ℙ', '1': '𝟙' }

class Reader {
  private at = 0
  private readonly source: string
  constructor(source: string) {
    this.source = source
  }

  /** Reads until `stop`, or to the end. */
  read(math: boolean, stop = ''): Node[] {
    const out: Node[] = []
    while (this.at < this.source.length) {
      if (stop && this.source.startsWith(stop, this.at)) {
        this.at += stop.length
        return out
      }
      const char = this.source[this.at]!
      if (char === '\\') out.push(...this.command(math))
      else if (char === '{') {
        this.at++
        out.push(...this.read(math, '}'))
      } else if (char === '}') this.at++
      else if (char === '$') out.push(...this.dollars(math))
      else if (math && (char === '^' || char === '_')) {
        this.at++
        out.push({ style: char === '^' ? 'sup' : 'sub', children: this.argument(true) })
      } else if (char === '~') {
        this.at++
        out.push(' ')
      } else if (!math && /^(?:``|'')/.test(this.source.slice(this.at, this.at + 2))) {
        out.push(char === '`' ? '“' : '”')
        this.at += 2
      } else if (math && char === '-') {
        this.at++
        out.push('−')
      } else if (math && char === '=') {
        this.at++
        out.push(' = ')
      } else {
        const letter = String.fromCodePoint(this.source.codePointAt(this.at)!)
        this.at += letter.length
        out.push(letter)
      }
    }
    return out
  }

  private dollars(math: boolean): Node[] {
    const mark = this.source.startsWith('$$', this.at) ? '$$' : '$'
    // "$5 and $10" is money: formulas have no space inside the signs and no digit after them.
    const end = this.source.indexOf(mark, this.at + mark.length)
    const inside = this.source.slice(this.at + mark.length, end)
    const formula = !math && end > 0 && inside !== '' && (mark === '$$' || (!/^\s|\s$/.test(inside) && !/^\d/.test(this.source.slice(end + 1))))
    if (!formula) {
      this.at++
      return math ? [] : ['$']
    }
    this.at = end + mark.length
    return new Reader(inside).read(true)
  }

  private command(math: boolean): Node[] {
    const match = /^\\([A-Za-z]+|[^A-Za-z])/.exec(this.source.slice(this.at))
    if (!match) {
      this.at++
      return ['\\']
    }
    const name = match[1]!
    this.at += match[0].length
    if (name === '(' || name === '[') return this.read(true, name === '(' ? '\\)' : '\\]')
    if (/^[%&_#${}]$/.test(name)) return [name]
    if (Object.hasOwn(ACCENTS, name) && !(name === 'c' || name === 'v' ? this.source[this.at] !== '{' : false)) {
      const text = toText(this.argument(math))
      return [text.length === 1 ? text + ACCENTS[name] : text]
    }
    const letters = /[A-Za-z]$/.test(name)
    if (Object.hasOwn(SYMBOLS, name)) {
      // LaTeX ignores the space that ends a command name. Outside formulas "\alpha {}" is rare, so keep it there.
      if (letters && math) this.skipSpace()
      const symbol = SYMBOLS[name]!
      return [math && RELATIONS.has(symbol) ? ` ${symbol} ` : symbol]
    }
    if (Object.hasOwn(SPACES, name)) return [SPACES[name]!]
    if (HIDDEN.has(name)) {
      this.skipSpace()
      if (name === 'left' || name === 'right') if (this.source[this.at] === '.') this.at++
      return []
    }
    if (HIDDEN_WITH_ARGUMENT.has(name)) {
      this.argument(math)
      return []
    }
    if (Object.hasOwn(STYLES, name)) return [{ style: STYLES[name]!, children: this.argument(math) }]
    if (name === 'frac' || name === 'tfrac' || name === 'dfrac') {
      const [top, bottom] = [this.argument(math), this.argument(math)]
      return [...grouped(top), '/', ...grouped(bottom)]
    }
    if (name === 'sqrt') return ['√', ...grouped(this.argument(math))]
    if (name === 'mathbb') return [...toText(this.argument(math))].map((c) => DOUBLE[c] ?? c)
    if (name === 'href') {
      this.argument(false)
      return this.argument(math)
    }
    if (this.source[this.at] === '{') return this.argument(math && !name.startsWith('text')) // \mathcal{L}, \text{loss}, \url{...}
    return letters ? [name] : [] // \log, \max and anything unknown
  }

  private skipSpace(): void {
    while (this.source[this.at] === ' ') this.at++
  }

  /** The next group in braces, or the next single sign. */
  private argument(math: boolean): Node[] {
    this.skipSpace()
    const char = this.source[this.at]
    if (char === undefined) return []
    if (char === '{') {
      this.at++
      return this.read(math, '}')
    }
    if (char === '\\') return this.command(math)
    this.at++
    return [char]
  }
}

const grouped = (nodes: Node[]): Node[] => (/^[\p{L}\p{N}.∞]*$/u.test(toText(nodes)) ? nodes : ['(', ...nodes, ')'])

const RAISED = new Map([...'0123456789+−-n()'].map((c, i) => [c, [...'⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻ⁿ⁽⁾'][i]!]))
const LOWERED = new Map([...'0123456789+−-()'].map((c, i) => [c, [...'₀₁₂₃₄₅₆₇₈₉₊₋₋₍₎'][i]!]))

const tidy = (text: string) => text.replace(/ {2,}/g, ' ')

function toText(nodes: Node[]): string {
  return tidy(nodes
    .map((node) => {
      if (typeof node === 'string') return node
      const inside = toText(node.children)
      if (node.style !== 'sub' && node.style !== 'sup') return inside
      const [map, mark] = node.style === 'sup' ? [RAISED, '^'] : [LOWERED, '_']
      if ([...inside].every((c) => map.has(c))) return [...inside].map((c) => map.get(c)).join('')
      return mark + (inside.length > 1 ? `(${inside})` : inside)
    })
    .join(''))
}

const parse = (text: string): Node[] => new Reader(text.replace(/\s+/g, ' ').trim()).read(false)

/** The text without any LaTeX, for titles, labels and other places that take only text. */
export const plain = (text: string): string => (/[\\$~`{}]|''/.test(text) ? toText(parse(text)) : text.replace(/\s+/g, ' ').trim())

/** The text with real subscripts, superscripts, bold and italics. */
export function Tex({ children }: { children: string }): ReactNode {
  return show(parse(children))
}

function show(nodes: Node[]): ReactNode {
  const out: ReactNode[] = []
  let text = ''
  const flush = () => {
    if (text) out.push(tidy(text))
    text = ''
  }
  for (const node of nodes) {
    if (typeof node === 'string') {
      text += node
      continue
    }
    flush()
    const Tag = node.style
    out.push(<Tag key={out.length}>{show(node.children)}</Tag>)
  }
  flush()
  return out.map((part, i) => <Fragment key={i}>{part}</Fragment>)
}
