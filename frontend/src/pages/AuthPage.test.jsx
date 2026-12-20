import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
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

afterEach(() => { cleanup(); vi.clearAllMocks(); sessionStorage.clear() })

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
})
