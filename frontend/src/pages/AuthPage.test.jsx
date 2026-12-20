import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { auth, api, signInWithPassword, cognitoUserManager } = vi.hoisted(() => ({
  auth: {
    signUp: vi.fn().mockResolvedValue({ isSignUpComplete: false }),
    confirmSignUp: vi.fn().mockResolvedValue({ isSignUpComplete: true }),
    resendSignUpCode: vi.fn().mockResolvedValue({}),
    resetPassword: vi.fn().mockResolvedValue({}),
    confirmResetPassword: vi.fn().mockResolvedValue(),
  },
  api: { getMyProfile: vi.fn().mockResolvedValue({ onboarding_required: true }) },
  signInWithPassword: vi.fn().mockResolvedValue({ profile: { name: 'Anirban' } }),
  cognitoUserManager: { signinRedirect: vi.fn().mockResolvedValue() },
}))

vi.mock('../app/api.js', () => ({ api }))
vi.mock('../app/cognito-auth.js', () => ({ cognitoAuth: auth, safeAuthMessage: () => 'Cognito request failed.', signInWithPassword }))
vi.mock('../app/cognito.js', () => ({ cognitoUserManager }))

import AuthPage from './AuthPage.jsx'

afterEach(() => { cleanup(); vi.clearAllMocks(); sessionStorage.clear(); localStorage.clear() })

describe('branded Cognito authentication screens', () => {
  it('creates a Cognito account and sends the user to email verification without storing the password', async () => {
    render(<MemoryRouter><AuthPage mode="signup" /></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Anirban Banerjee' } })
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'ANIRBAN@example.com' } })
    fireEvent.change(screen.getByPlaceholderText('Create a password'), { target: { value: 'SecretPass1!' } })
    fireEvent.change(screen.getByPlaceholderText('Enter it once more'), { target: { value: 'SecretPass1!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    await waitFor(() => expect(auth.signUp).toHaveBeenCalled())
    expect(auth.signUp).toHaveBeenCalledWith({ username: 'anirban@example.com', password: 'SecretPass1!', options: { userAttributes: { email: 'anirban@example.com', name: 'Anirban Banerjee' } } })
    expect(sessionStorage.getItem('santabridge.pending-password')).toBeNull()
  })

  it('confirms the email code through Cognito', async () => {
    render(<MemoryRouter><AuthPage mode="verify" /></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'anirban@example.com' } })
    fireEvent.change(screen.getByLabelText('Verification code'), { target: { value: '123456' } })
    fireEvent.click(screen.getByRole('button', { name: 'Verify email' }))
    await screen.findByText(/enter the code/i)
    expect(auth.confirmSignUp).toHaveBeenCalledWith({ username: 'anirban@example.com', confirmationCode: '123456' })
  })

  it('starts the email password recovery flow', async () => {
    render(<MemoryRouter><AuthPage mode="forgot" /></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'anirban@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reset code' }))
    await screen.findByText(/reset code was sent/i)
    expect(auth.resetPassword).toHaveBeenCalledWith({ username: 'anirban@example.com' })
  })

  it('resumes email verification after the registration page is reopened', () => {
    localStorage.setItem('santabridge.pending-email', 'anirban@example.com')
    localStorage.setItem('santabridge.pending-next', '/join/evt_1')
    render(<MemoryRouter initialEntries={['/verify-email']}><AuthPage mode="verify" /></MemoryRouter>)
    expect(screen.queryByLabelText('Email address')).toBeNull()
    expect(screen.getByLabelText('Verification code')).toBeTruthy()
    expect(screen.getByText(/code sent to anirban@example.com/i)).toBeTruthy()
  })

  it('starts a resend cooldown after requesting another verification code', async () => {
    render(<MemoryRouter initialEntries={[{ pathname: '/verify-email', state: { email: 'anirban@example.com' } }]}><AuthPage mode="verify" /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: /did not receive the code/i }))
    await waitFor(() => expect(auth.resendSignUpCode).toHaveBeenCalledWith({ username: 'anirban@example.com' }))
    const resendButton = await screen.findByRole('button', { name: 'Resend available in 30s' })
    expect(resendButton.disabled).toBe(true)
    expect(localStorage.getItem('santabridge.resend-after:anirban@example.com')).not.toBeNull()
  })

  it('backs off for longer when Cognito rate-limits a resend', async () => {
    auth.resendSignUpCode.mockRejectedValueOnce(Object.assign(new Error(), { name: 'TooManyRequestsException' }))
    render(<MemoryRouter initialEntries={[{ pathname: '/verify-email', state: { email: 'anirban@example.com' } }]}><AuthPage mode="verify" /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: /did not receive the code/i }))
    const resendButton = await screen.findByRole('button', { name: 'Resend available in 60s' })
    expect(resendButton.disabled).toBe(true)
    expect(localStorage.getItem('santabridge.resend-after:anirban@example.com')).not.toBeNull()
  })

  it('offers neutral verification recovery when sign-up reports a duplicate username', async () => {
    auth.signUp.mockRejectedValueOnce(Object.assign(new Error(), { name: 'UsernameExistsException' }))
    render(<MemoryRouter><Routes><Route path="/" element={<AuthPage mode="signup" />} /><Route path="/verify-email" element={<AuthPage mode="verify" />} /></Routes></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Anirban Banerjee' } })
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'anirban@example.com' } })
    fireEvent.change(screen.getByPlaceholderText('Create a password'), { target: { value: 'SecretPass1!' } })
    fireEvent.change(screen.getByPlaceholderText('Enter it once more'), { target: { value: 'SecretPass1!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText(/if this email still needs verification/i)).toBeTruthy()
    await screen.findByLabelText('Verification code')
    expect(screen.getByRole('button', { name: /send another/i })).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Already verified? Sign in' })).toBeTruthy()
  })

  it('offers verification recovery after an unconfirmed sign-in without persisting the password', async () => {
    signInWithPassword.mockRejectedValueOnce(Object.assign(new Error(), { name: 'UserNotConfirmedException' }))
    render(<MemoryRouter initialEntries={['/login']}><Routes><Route path="/login" element={<AuthPage mode="login" />} /><Route path="/verify-email" element={<AuthPage mode="verify" />} /></Routes></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'anirban@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'SecretPass1!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText(/if this email needs verification/i)).toBeTruthy()
    await screen.findByLabelText('Verification code')
    expect(localStorage.getItem('santabridge.pending-email')).toBe('anirban@example.com')
    expect(localStorage.getItem('santabridge.pending-password')).toBeNull()
  })
})
