import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { auth, profile } = vi.hoisted(() => ({
  auth: { signoutRedirect: vi.fn(), isAuthenticated: true, user: { profile: { sub: 'sub-1' } } },
  profile: { userId: 'sub-1', name: 'Asha' },
}))

vi.mock('./api.js', () => ({ api: { myIdentity: vi.fn().mockResolvedValue({ sub: 'sub-1' }) } }))
vi.mock('./identity.js', () => ({
  activeProfile: () => profile,
  useIdentity: () => ({ auth, profiles: [profile], activeUserId: profile.userId }),
}))

import AppShell from './AppShell.jsx'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('Cognito logout', () => {
  it('starts OIDC sign-out through Cognito', () => {
    render(<MemoryRouter><AppShell /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: /signed in as asha/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /sign out/i }))
    expect(auth.signoutRedirect).toHaveBeenCalledTimes(1)
  })
})
