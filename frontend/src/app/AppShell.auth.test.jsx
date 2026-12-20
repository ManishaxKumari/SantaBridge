import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { auth, profile, cognitoLogout, api } = vi.hoisted(() => ({
  auth: { signoutRedirect: vi.fn(), isAuthenticated: true, user: { profile: { sub: 'sub-1' } } },
  profile: { userId: 'sub-1', name: 'Asha' },
  cognitoLogout: vi.fn().mockResolvedValue(),
  api: {
    myIdentity: vi.fn().mockResolvedValue({ sub: 'sub-1' }),
    getMyProfile: vi.fn().mockResolvedValue({ onboarding_required: false }),
    listMyAddresses: vi.fn().mockResolvedValue([]),
  },
}))

vi.mock('./api.js', () => ({ api }))
vi.mock('./cognito-auth.js', () => ({ redirectCognitoLogout: cognitoLogout }))
vi.mock('./identity.js', () => ({
  activeProfile: () => profile,
  useIdentity: () => ({ auth, profiles: [profile], activeUserId: profile.userId }),
}))

import AppShell from './AppShell.jsx'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  localStorage.removeItem('santabridge.address-setup-dismissed:sub-1')
})

describe('signed-in app shell', () => {
  it('clears the Cognito session and signs out', async () => {
    render(<MemoryRouter><AppShell /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: /signed in as asha/i }))
    fireEvent.click(screen.getByRole('menuitem', { name: /sign out/i }))
    await vi.waitFor(() => expect(cognitoLogout).toHaveBeenCalledTimes(1))
  })

  it('opens address setup after sign-in when no address has been saved yet', async () => {
    render(<MemoryRouter initialEntries={['/events']}><Routes>
      <Route element={<AppShell />}>
        <Route path="/events" element={<p>My events screen</p>} />
        <Route path="/account/addresses" element={<p>Address setup screen</p>} />
      </Route>
    </Routes></MemoryRouter>)

    expect(await screen.findByText('Address setup screen')).toBeTruthy()
    expect(api.listMyAddresses).toHaveBeenCalledOnce()
  })
})
