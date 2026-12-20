import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { auth } = vi.hoisted(() => ({
  auth: { isAuthenticated: false, isLoading: false, signinRedirect: vi.fn() },
}))

vi.mock('react-oidc-context', () => ({ useAuth: () => auth }))

import Profile from './Profile.jsx'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  sessionStorage.clear()
})

describe('Cognito hosted authentication entry', () => {
  it('starts the hosted email-password sign-in and exposes hosted registration and recovery', () => {
    render(<MemoryRouter><Profile /></MemoryRouter>)

    expect(screen.getByText(/email address and password/i)).toBeTruthy()
    expect(screen.getByText(/create an account or reset your password/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /continue to secure sign in/i }))

    expect(auth.signinRedirect).toHaveBeenCalledTimes(1)
    expect(sessionStorage.getItem('santabridge.login-next')).toBe('/events')
  })
})
