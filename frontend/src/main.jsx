import { lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider } from 'react-oidc-context'
import { cognitoUserManager, finishCognitoSignIn } from './app/cognito.js'
import './styles.css'
import './app/app.css'
import AppShell from './app/AppShell.jsx'

// The 3D landing page is heavy; app screens shouldn't pay for three.js.
const Landing = lazy(() => import('./pages/Landing.jsx'))
const Profile = lazy(() => import('./pages/Profile.jsx'))
const CreateEvent = lazy(() => import('./pages/CreateEvent.jsx'))
const JoinEvent = lazy(() => import('./pages/JoinEvent.jsx'))
const MyEvents = lazy(() => import('./pages/MyEvents.jsx'))
const EventDashboard = lazy(() => import('./pages/EventDashboard.jsx'))
const NotFound = lazy(() => import('./pages/NotFound.jsx'))

createRoot(document.getElementById('root')).render(
  <AuthProvider userManager={cognitoUserManager} onSigninCallback={finishCognitoSignIn}>
    <BrowserRouter>
      <Suspense fallback={<div className="route-loading">Shaking the snow globe…</div>}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route element={<AppShell />}>
            <Route path="/login" element={<Profile />} />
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
