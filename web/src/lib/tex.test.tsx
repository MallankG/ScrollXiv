import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { plain, Tex } from './tex'

const html = (text: string) => render(<Tex>{text}</Tex>).container.innerHTML

describe('LaTeX in abstracts', () => {
  it.each([
    ['costs $O(n^2)$ and $x_{i+1}$', 'costs O(n<sup>2</sup>) and x<sub>i+1</sub>'],
    ['\\textbf{Bold \\emph{both}} text', '<strong>Bold <em>both</em></strong> text'],
    ['$\\alpha \\leq 10^{-3}$', 'α ≤ 10<sup>−3</sup>'],
    ['$\\frac{a}{b+1}$ and $\\sqrt{n}$', 'a/(b+1) and √n'],
    ['$\\mathbf{W} \\in \\mathbb{R}^{d}$', '<strong>W</strong> ∈ ℝ<sup>d</sup>'],
    ['$\\mathcal{L}_\\text{loss}$', 'L<sub>loss</sub>'],
    ['$\\hat{y}$ and Erd\\H{o}s and Schr\\"odinger', 'ŷ and Erdos and Schrödinger'.normalize('NFD')],
    ['see \\href{https://x.org}{our page}', 'see our page'],
    ['``quoted\'\' and 95\\% ~done', '“quoted” and 95% done'],
    ['\\(k\\)-means as in \\cite{lloyd}', 'k-means as in '],
  ])('%s', (source, expected) => {
    expect(html(source).normalize('NFD')).toBe(expected.normalize('NFD'))
  })

  it('leaves money alone', () => {
    expect(plain('from $5 to $10 per hour, or $20')).toBe('from $5 to $10 per hour, or $20')
  })
  it('never turns text into markup', () => {
    expect(html('<img src=x onerror=alert(1)> $<b>$')).toBe('&lt;img src=x onerror=alert(1)&gt; &lt;b&gt;')
  })
  it('never fails on broken input', () => {
    for (const bad of ['\\', '$', '$$', '{', '}}', '$x^', '$x^$', '\\textbf{open', '\\frac', '$\\frac{1$', '\\constructor', '$_$', '\\(', '😀 $😀$']) {
      expect(() => html(bad)).not.toThrow()
    }
    expect(plain('$\\constructor{x}$ \\weird')).toBe('x weird')
  })
  it('has a plain text form for titles and labels', () => {
    expect(plain('$E=mc^2$, $x_1$, $x^{ab}$, $10^{-3}$')).toBe('E = mc², x₁, x^(ab), 10⁻³')
    expect(plain('  just\n words ')).toBe('just words')
  })
})
