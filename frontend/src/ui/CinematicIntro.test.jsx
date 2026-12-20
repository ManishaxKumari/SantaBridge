import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import CinematicIntro, { introWasSeen } from './CinematicIntro.jsx'

afterEach(() => {
  cleanup()
  sessionStorage.clear()
})

describe('CinematicIntro', () => {
  it('plays the updated intro even if an older intro version was marked as seen', () => {
    sessionStorage.setItem('santabridge.brand-intro-seen', '1')
    expect(introWasSeen()).toBe(false)
  })

  it('lets visitors skip safely to the landing page and remembers the intro for this session', () => {
    const onLandingStart = vi.fn()
    const onComplete = vi.fn()
    render(
      <CinematicIntro
        sceneReady={false}
        controllerRef={{ current: { progress: 0 } }}
        onLandingStart={onLandingStart}
        onComplete={onComplete}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: /skip the santabridge introduction/i }))

    expect(onLandingStart).toHaveBeenCalledOnce()
    expect(onComplete).toHaveBeenCalledOnce()
    expect(introWasSeen()).toBe(true)
  })
})
