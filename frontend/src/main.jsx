import { lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider } from 'react-oidc-context'
import { cognitoUserManager, finishCognitoSignIn } from './app/cognito.js'
import './styles.css'
import './app/app.css'
import './app/auth.css'
import AppShell from './app/AppShell.jsx'
import BrandLogo from './brand/BrandLogo.jsx'

// The 3D landing page is heavy; app screens shouldn't pay for three.js.
const Landing = lazy(() => import('./pages/Landing.jsx'))
const AuthPage = lazy(() => import('./pages/AuthPage.jsx'))
const Onboarding = lazy(() => import('./pages/Onboarding.jsx'))
const Addresses = lazy(() => import('./pages/Addresses.jsx'))
const CreateEvent = lazy(() => import('./pages/CreateEvent.jsx'))
const JoinEvent = lazy(() => import('./pages/JoinEvent.jsx'))
const MyEvents = lazy(() => import('./pages/MyEvents.jsx'))
const EventDashboard = lazy(() => import('./pages/EventDashboard.jsx'))
const NotFound = lazy(() => import('./pages/NotFound.jsx'))

createRoot(document.getElementById('root')).render(
  <AuthProvider userManager={cognitoUserManager} onSigninCallback={finishCognitoSignIn}>
    <BrowserRouter>
      <Suspense fallback={<div className="route-loading"><BrandLogo variant="icon" tone="gold" /><span>SantaBridge</span></div>}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<AuthPage mode="login" />} />
          <Route path="/signup" element={<AuthPage mode="signup" />} />
          <Route path="/verify-email" element={<AuthPage mode="verify" />} />
          <Route path="/forgot-password" element={<AuthPage mode="forgot" />} />
          <Route element={<AppShell />}>
            <Route path="/onboarding" element={<Onboarding />} />
            <Route path="/account/addresses" element={<Addresses />} />
            <Route path="/create" element={<CreateEvent />} />
            <Route path="/join" element={<JoinEvent />} />
            <Route path="/join/:eventId" element={<JoinEvent />} />
            <Route path="/events" element={<MyEvents />} />
            <Route path="/events/:eventId" element={<EventDashboard />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  </AuthProvider>,
)
