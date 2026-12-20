import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { api, member } = vi.hoisted(() => ({
  api: {
    resolveInvitation: vi.fn(), myEvents: vi.fn(), join: vi.fn(),
    getMyEventPrivacy: vi.fn(), listMyAddresses: vi.fn(), saveMyEventPrivacy: vi.fn(),
  },
  member: { userId: 'sub-member', name: 'Asha' },
}))

vi.mock('../app/api.js', () => ({ api }))
vi.mock('../app/identity.js', () => ({
  activeProfile: () => member,
  useIdentity: () => ({ profiles: [member], activeUserId: member.userId }),
}))

import JoinEvent from './JoinEvent.jsx'

const invitationCode = 'a'.repeat(40)
const event = {
  event_id: 'evt-1', name: 'Winter exchange',
  budget: { amount: '1000.00', currency: 'INR' },
  join_deadline: '2099-12-31T23:59:00Z', active_participant_count: 2,
}

afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('event privacy choices after joining', () => {
  it('asks the new member for event-only phone and address consent and saves No by default', async () => {
    api.resolveInvitation.mockResolvedValue(event)
    api.myEvents.mockResolvedValue([])
    api.join.mockResolvedValue({ participant_id: 'par-1' })
    api.getMyEventPrivacy.mockResolvedValue({ share_phone: false, share_address: false, revision: 1 })
    api.listMyAddresses.mockResolvedValue([])
    api.saveMyEventPrivacy.mockResolvedValue({ share_phone: false, share_address: false, revision: 2 })

    render(<MemoryRouter initialEntries={[`/join#${invitationCode}`]}><Routes>
      <Route path="/join" element={<JoinEvent />} />
      <Route path="/events/:eventId" element={<p>Event opened</p>} />
    </Routes></MemoryRouter>)

    fireEvent.click(await screen.findByRole('button', { name: /join the exchange/i }))
    expect(await screen.findByText(/may active event participants see your phone number/i)).toBeTruthy()
    expect(screen.getByText(/would you like to share an address with your secret santa/i)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /save privacy choices/i }))

    await waitFor(() => expect(api.saveMyEventPrivacy).toHaveBeenCalledWith('evt-1', {
      share_phone: false, share_address: false, selected_address_id: null, expected_revision: 1,
    }))
    expect(await screen.findByText('Event opened')).toBeTruthy()
  })
})
