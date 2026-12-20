import { CognitoAuth, sessionStorageAdapter } from 'amazon-cognito-identity-js'
import { User } from 'oidc-client-ts'
import { cognitoUserManager } from './cognito.js'

const region = import.meta.env.VITE_COGNITO_REGION ?? 'ap-south-1'
const userPoolId = import.meta.env.VITE_COGNITO_USER_POOL_ID ?? 'ap-south-1_Iba53vHv3'
const clientId = import.meta.env.VITE_COGNITO_CLIENT_ID ?? '6htvh13alk1fjbsdi0utrdf80r'

/** Direct Cognito SRP/email operations for the branded form screens.
 * The existing OIDC authorization-code + PKCE manager remains in place for
 * hosted/federated sign-in and is populated after a direct password sign-in.
 */
export const cognitoAuth = new CognitoAuth({
  userPoolId,
  clientId,
  region,
  tokenStorage: sessionStorageAdapter,
})

export async function publishCognitoSession() {
  const { tokens } = await cognitoAuth.fetchAuthSession()
  if (!tokens?.accessToken || !tokens.idToken) throw new Error('Cognito did not return a complete session.')
  const profile = tokens.idToken.payload
  const user = new User({
    access_token: tokens.accessToken.toString(),
    id_token: tokens.idToken.toString(),
    token_type: 'Bearer',
    profile,
    scope: 'openid email profile',
  })
  await cognitoUserManager.storeUser(user)
  await cognitoUserManager.events.load(user)
  return user
}

export async function signInWithPassword(email, password) {
  const result = await cognitoAuth.signIn({ username: email, password })
  if (!result.isSignedIn) {
    throw new Error('Cognito requested an additional sign-in step. Use the hosted sign-in page or contact support.')
  }
  return publishCognitoSession()
}

export async function signOutCognitoSession() {
  try {
    await cognitoAuth.signOut({ global: false })
  } catch {
    // A session may have originated from the hosted OIDC/PKCE flow and not
    // exist in this SDK's local store. Still clear the shared OIDC session.
  } finally {
    await cognitoUserManager.removeUser()
    await cognitoUserManager.events.unload()
  }
}

export async function redirectCognitoLogout() {
  await signOutCognitoSession()
  const domain = import.meta.env.VITE_COGNITO_DOMAIN ?? 'https://ap-south-1iba53vhv3.auth.ap-south-1.amazoncognito.com'
  const logout = new URL('/logout', domain)
  logout.searchParams.set('client_id', clientId)
  logout.searchParams.set('logout_uri', import.meta.env.VITE_COGNITO_LOGOUT_URI ?? `${window.location.origin}/`)
  window.location.assign(logout)
}

export function safeAuthMessage(error) {
  const code = error?.name ?? error?.code
  const messages = {
    UsernameExistsException: 'We could not complete sign up. If you already have an account, sign in or reset your password; otherwise check the email address and try again.',
    UserNotConfirmedException: 'If this email needs verification, request a new code to continue. Otherwise, return to sign in.',
    UserNotFoundException: 'If this email is registered, follow the instructions sent to it. Check the address and try again.',
    NotAuthorizedException: 'Email or password is incorrect. Check them and try again.',
    CodeMismatchException: 'That code is incorrect. Check the email and try again.',
    ExpiredCodeException: 'That code has expired. Request a new one and try again.',
    CodeDeliveryFailureException: 'We could not deliver the email code. Check your email address or try again later.',
    TooManyRequestsException: 'Too many attempts. Please wait a little before trying again.',
    LimitExceededException: 'Too many attempts. Please wait a little before trying again.',
  }
  if (messages[code]) return messages[code]
  if (error instanceof TypeError) return 'Could not reach Cognito. Check your connection and try again.'
  return 'Cognito could not complete that request. Check your details and try again.'
}
