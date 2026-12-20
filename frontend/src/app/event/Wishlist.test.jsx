import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { api } = vi.hoisted(() => ({ api: { getWishlist: vi.fn(), saveWishlist: vi.fn() } }))
vi.mock('../api.js', () => ({ api }))

import Wishlist from './Wishlist.jsx'

const event = {
  event_id: 'evt-1', status: 'open', wishlist_deadline: '2099-12-31T23:59:00Z',
  budget: { amount: '1000.00', currency: 'INR' },
}

afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('flexible wishlist form', () => {
  it('saves a title-only idea without inventing a price or product data', async () => {
    api.getWishlist.mockResolvedValue({ submitted: false, items: [], discovery: null })
    api.saveWishlist.mockResolvedValue({
      items: [{ item_id: 'wli-1', product_name: 'A cosy scarf', description: null, estimated_price: null, max_preferred_price: null, product_url: null, currency: 'INR', amazon_search_url: 'https://www.amazon.in/s?k=A+cosy+scarf&rh=p_36%3A0-100000' }],
      discovery: { amazon_search_url: 'https://www.amazon.in/s?k=gift+ideas&rh=p_36%3A0-100000', max_price: '1000.00' },
    })
    render(<Wishlist event={event} userId="sub-1" />)

    fireEvent.click(await screen.findByRole('button', { name: /add another idea/i }))
    fireEvent.change(await screen.findByLabelText('Gift 1 title'), { target: { value: 'A cosy scarf' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save wishlist' }))

    await waitFor(() => expect(api.saveWishlist).toHaveBeenCalledWith('evt-1', 'sub-1', [{
      product_name: 'A cosy scarf', description: null, estimated_price: null, max_preferred_price: null, product_url: null,
    }]))
    expect(await screen.findByText(/Browse Amazon\.in under/)).toBeTruthy()
  })

  it('submits optional price, details and an Amazon product link', async () => {
    api.getWishlist.mockResolvedValue({ submitted: false, items: [], discovery: null })
    api.saveWishlist.mockResolvedValue({ items: [], discovery: null })
    render(<Wishlist event={event} userId="sub-1" />)

    fireEvent.click(await screen.findByRole('button', { name: /add another idea/i }))
    fireEvent.change(await screen.findByLabelText('Gift 1 title'), { target: { value: 'Steel bottle' } })
    fireEvent.change(screen.getByLabelText('Gift 1 details'), { target: { value: 'Blue, one litre' } })
    fireEvent.change(screen.getByLabelText('Gift 1 estimated price'), { target: { value: '700' } })
    fireEvent.change(screen.getByLabelText('Gift 1 maximum preferred price'), { target: { value: '800' } })
    fireEvent.change(screen.getByLabelText('Gift 1 Amazon product link'), { target: { value: 'https://www.amazon.in/dp/B012345678' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save wishlist' }))

    await waitFor(() => expect(api.saveWishlist).toHaveBeenCalledWith('evt-1', 'sub-1', [{
      product_name: 'Steel bottle', description: 'Blue, one litre', estimated_price: '700', max_preferred_price: '800', product_url: 'https://www.amazon.in/dp/B012345678',
    }]))
  })
})
