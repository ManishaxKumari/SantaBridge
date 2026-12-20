import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { auth, profile, cognitoLogout } = vi.hoisted(() => ({
  auth: { signoutRedirect: vi.fn(), isAuthenticated: true, user: { profile: { sub: 'sub-1' } } },
  profile: { userId: 'sub-1', name: 'Asha' },
  cognitoLogout: vi.fn().mockResolvedValue(),
}))

vi.mock('./api.js', () => ({ api: { myIdentity: vi.fn().mockResolvedValue({ sub: 'sub-1' }), getMyProfile: vi.fn().mockResolvedValue({ onboarding_required: false }) } }))
vi.mock('./cognito-auth.js', () => ({ redirectCognitoLogout: cognitoLogout }))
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
  it('clears the Cognito session and signs out', async () => {
    render(<MemoryRouter><AppShell /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: /signed in as asha/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /sign out/i }))
    await vi.waitFor(() => expect(cognitoLogout).toHaveBeenCalledTimes(1))
  })
})
