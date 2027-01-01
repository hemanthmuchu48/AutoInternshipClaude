import { StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import './index.css'
import { AuthProvider, useAuth } from './auth'
import { Spinner, ToastProvider } from './components/ui'
import Layout from './components/Layout'
import Landing from './pages/Landing'
import { Login, Register } from './pages/Auth'
import DashboardPage from './pages/Dashboard'
import Discover from './pages/Discover'
import InternshipPage from './pages/Internship'
import Applications from './pages/Applications'
import ApplicationPage from './pages/Application'
import ProfilePage from './pages/Profile'
import SettingsPage from './pages/Settings'
import NotificationsPage from './pages/Notifications'
import NotFound from './pages/NotFound'

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <Spinner />
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />
  return <>{children}</>
}

function GuestOnly({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <Spinner />
  if (!user) return <>{children}</>
  // Where to go once signed in: a page set by the form (new accounts go to their profile), else ?next=, else the dashboard
  const pending = sessionStorage.getItem('postAuth')
  sessionStorage.removeItem('postAuth')
  const next = new URLSearchParams(loc.search).get('next')
  const target = pending || (next && next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard')
  return <Navigate to={target} replace />
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/login" element={<GuestOnly><Login /></GuestOnly>} />
            <Route path="/register" element={<GuestOnly><Register /></GuestOnly>} />
            <Route element={<RequireAuth><Layout /></RequireAuth>}>
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/discover" element={<Discover />} />
              <Route path="/internships/:id" element={<InternshipPage />} />
              <Route path="/applications" element={<Applications />} />
              <Route path="/applications/:id" element={<ApplicationPage />} />
              <Route path="/profile" element={<ProfilePage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="/notifications" element={<NotificationsPage />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Routes>
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
