import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { api, profile } = vi.hoisted(() => ({
  api: {
    myEvents: vi.fn(),
    getEvent: vi.fn(),
    participants: vi.fn(),
    listInvitations: vi.fn(),
    createInvitation: vi.fn(),
    resolveInvitation: vi.fn(),
    getPreferences: vi.fn(),
  },
  profile: { userId: 'organizer-sub', name: 'Anirban' },
}))

vi.mock('../app/api.js', () => ({ api }))
vi.mock('../app/identity.js', () => ({
  activeProfile: () => profile,
  heldCode: () => null,
  rememberInvitation: vi.fn(),
  useIdentity: () => ({ profiles: [profile], activeUserId: profile.userId }),
}))
vi.mock('../app/event/Organizer.jsx', () => ({ default: () => null }))
vi.mock('../app/event/Invitations.jsx', () => ({ default: () => null }))
vi.mock('../app/event/Assignment.jsx', () => ({ default: () => null }))
vi.mock('../app/event/Wishlist.jsx', () => ({ default: () => null }))
vi.mock('../app/event/DrawSettings.jsx', () => ({ default: () => null }))
vi.mock('../app/event/Withdraw.jsx', () => ({ default: () => null }))

import EventDashboard from './EventDashboard.jsx'
import JoinEvent from './JoinEvent.jsx'

const event = {
  event_id: 'evt-1',
  organizer_id: 'organizer-sub',
  name: 'Winter exchange',
  status: 'open',
  budget: { amount: '1000.00', currency: 'INR' },
  join_deadline: '2099-12-31T23:59:00Z',
  wishlist_deadline: '2099-12-31T23:59:00Z',
}

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('organizer joining their own event', () => {
  it('opens the invitation preview instead of rendering a blank page', async () => {
    api.myEvents.mockResolvedValue([])
    api.getEvent.mockResolvedValue(event)
    api.participants.mockResolvedValue({ items: [] })
    api.getPreferences.mockResolvedValue({ participant_id: null })
    api.listInvitations.mockResolvedValue([])
    api.createInvitation.mockResolvedValue({ invitation_id: 'inv-1', code: 'a'.repeat(40) })
    api.resolveInvitation.mockResolvedValue({ ...event, active_participant_count: 1 })

    render(
      <MemoryRouter initialEntries={['/events/evt-1']}>
        <Routes>
          <Route path="/events/:eventId" element={<EventDashboard />} />
          <Route path="/join" element={<JoinEvent />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.click(await screen.findByRole('button', { name: /join the exchange/i }))

    expect(await screen.findByText('Winter exchange')).toBeTruthy()
    expect(await screen.findByRole('button', { name: /join the exchange/i })).toBeTruthy()
    expect(api.resolveInvitation).toHaveBeenCalledWith('a'.repeat(40))
  })
})
