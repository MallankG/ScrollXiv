import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { topics } from '../lib/topics'
import { drawings } from './drawings'
import { Figure } from './Figure'

const draw = (topic: string | undefined, seed: string) => render(<Figure topic={topic} seed={seed} />).container.innerHTML

describe('card drawings', () => {
  it('has one for every topic in shared/topics.json', () => {
    expect(Object.keys(drawings).sort()).toEqual(topics.map((t) => t.id).sort())
  })
  it.each(topics.map((t) => t.id))('%s: the same paper always looks the same, others differ, and numbers are valid', (topic) => {
    expect(draw(topic, 'a')).toBe(draw(topic, 'a'))
    expect(draw(topic, 'a')).not.toBe(draw(topic, 'b'))
    for (let i = 0; i < 40; i++) expect(draw(topic, `2612.${i}`)).not.toMatch(/NaN|Infinity|undefined/)
  })
  it('is hidden from screen readers and works without a topic', () => {
    expect(draw(undefined, 'a')).toContain('aria-hidden="true"')
    expect(draw('constructor-of-things', 'a')).toContain('<path')
  })
})
