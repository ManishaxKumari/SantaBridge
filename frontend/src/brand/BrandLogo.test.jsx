import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import BrandLogo from './BrandLogo.jsx'

afterEach(cleanup)

describe('BrandLogo', () => {
  it('renders the primary brand name and official tagline accessibly', () => {
    render(<BrandLogo variant="primary" />)
    expect(screen.getByRole('img', { name: /santabridge, sharing happiness this christmas eve\./i })).toBeTruthy()
  })

  it('supports a compact icon variant', () => {
    const { container } = render(<BrandLogo variant="icon" tone="gold" />)
    expect(container.querySelector('svg.brand-logo-mark')).toBeTruthy()
    expect(container.querySelector('.brand-logo-word')).toBeNull()
  })
})
