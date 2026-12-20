import { UserManager, WebStorageStateStore } from 'oidc-client-ts'

const region = import.meta.env.VITE_COGNITO_REGION ?? 'ap-south-1'
const poolId = import.meta.env.VITE_COGNITO_USER_POOL_ID ?? 'ap-south-1_Iba53vHv3'
const clientId = import.meta.env.VITE_COGNITO_CLIENT_ID ?? '6htvh13alk1fjbsdi0utrdf80r'
const authority =
  import.meta.env.VITE_COGNITO_AUTHORITY ?? `https://cognito-idp.${region}.amazonaws.com/${poolId}`

export const cognitoUserManager = new UserManager({
  authority,
  client_id: clientId,
  redirect_uri: import.meta.env.VITE_COGNITO_REDIRECT_URI ?? window.location.origin + '/',
  post_logout_redirect_uri: import.meta.env.VITE_COGNITO_LOGOUT_URI ?? window.location.origin + '/',
  response_type: 'code',
  scope: 'openid email profile',
  // Cognito SPA clients must be public clients. oidc-client-ts creates and
  // validates a PKCE verifier/challenge for the authorization-code flow.
  userStore: new WebStorageStateStore({ store: window.sessionStorage }),
  stateStore: new WebStorageStateStore({ store: window.sessionStorage }),
  automaticSilentRenew: true,
  monitorSession: false,
})

export function finishCognitoSignIn() {
  // Remove the one-time authorization code from the visible browser URL.
  const next = sessionStorage.getItem('santabridge.login-next')
  sessionStorage.removeItem('santabridge.login-next')
  const safeNext = next?.startsWith('/') && !next.startsWith('//') ? next : '/'
  window.history.replaceState({}, document.title, safeNext)
  window.dispatchEvent(new PopStateEvent('popstate'))
}
