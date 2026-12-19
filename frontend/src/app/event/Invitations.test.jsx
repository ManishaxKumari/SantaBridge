import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const { api, codes } = vi.hoisted(() => ({
  api: {
    listInvitations: vi.fn(),
    createInvitation: vi.fn(),
    revokeInvitation: vi.fn(),
  },
  codes: new Map(),
}))

vi.mock('../api.js', () => ({ api }))
vi.mock('../identity.js', () => ({
  heldCode: (id) => codes.get(id) ?? null,
  rememberInvitation: (invitation) => codes.set(invitation.invitation_id, invitation.code),
  forgetInvitation: (id) => codes.delete(id),
}))

import Invitations from './Invitations.jsx'

const event = {
  event_id: 'evt_test',
  name: 'Winter exchange',
  status: 'open',
  join_deadline: '2099-12-31T23:59:00Z',
}

const activeInvitation = {
  invitation_id: 'inv_existing',
  event_id: event.event_id,
  created_at: '2026-12-19T12:00:00Z',
  expires_at: '2099-12-20T12:00:00Z',
  status: 'active',
}

describe('invitation management integration', () => {
  beforeEach(() => {
    codes.clear()
    api.listInvitations.mockResolvedValue([activeInvitation])
    api.createInvitation.mockResolvedValue({
      invitation_id: 'inv_new',
      event_id: event.event_id,
      code: 'a-secret-invitation-code-that-is-never-persisted',
      expires_at: '2099-12-21T12:00:00Z',
    })
    api.revokeInvitation.mockResolvedValue({ status: 'revoked' })
  })

  afterEach(cleanup)

  it('loads persisted invitations on render and never creates one automatically', async () => {
    const view = render(<Invitations event={event} />)

    expect(await screen.findByText(/code cannot be retrieved again/i)).toBeTruthy()
    expect(api.listInvitations).toHaveBeenCalledWith(event.event_id)
    expect(api.createInvitation).not.toHaveBeenCalled()

    view.unmount()
    render(<Invitations event={event} />)
    expect(await screen.findByText(/code cannot be retrieved again/i)).toBeTruthy()
    expect(api.listInvitations).toHaveBeenCalledTimes(2)
    expect(api.createInvitation).not.toHaveBeenCalled()
  })

  it('creates a link only after the organizer clicks the create button', async () => {
    const user = userEvent.setup()
    api.listInvitations
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([{
        invitation_id: 'inv_new',
        event_id: event.event_id,
        created_at: '2026-12-19T12:00:00Z',
        expires_at: '2099-12-21T12:00:00Z',
        status: 'active',
      }])
    render(<Invitations event={event} />)

    await user.click(await screen.findByRole('button', { name: 'Create invite link' }))

    expect(await screen.findByText(/a-secret-invitation-code-that-is-never-persisted/)).toBeTruthy()
    expect(api.createInvitation).toHaveBeenCalledTimes(1)
    expect(api.createInvitation).toHaveBeenCalledWith(event.event_id, 168)
  })

  it('lets the organizer revoke a listed invitation and refreshes its status', async () => {
    const user = userEvent.setup()
    api.listInvitations
      .mockResolvedValueOnce([activeInvitation])
      .mockResolvedValueOnce([{ ...activeInvitation, status: 'revoked' }])
    render(<Invitations event={event} />)

    await user.click(await screen.findByRole('button', { name: 'Revoke' }))
    await user.click(screen.getByRole('button', { name: 'Yes, revoke' }))

    await waitFor(() => expect(api.revokeInvitation).toHaveBeenCalledWith(event.event_id, activeInvitation.invitation_id))
    expect(await screen.findByText('This invitation is revoked.')).toBeTruthy()
  })
})
