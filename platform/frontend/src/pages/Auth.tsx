import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth'
import { Logo } from '../components/Layout'
import { Button, ErrorBanner, Field, Input } from '../components/ui'

function Shell({ title, subtitle, children }: { title: string; subtitle: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-gradient-to-b from-brand-50 to-slate-50 px-4 py-10">
      <Logo className="mb-8" />
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <h1 className="text-xl font-bold text-slate-900">{title}</h1>
        <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
        <div className="mt-6">{children}</div>
      </div>
    </div>
  )
}

const safeNext = (n: string | null) => (n && n.startsWith('/') && !n.startsWith('//') ? n : '/dashboard')

export function Login() {
  const { login } = useAuth()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try { await login(email.trim(), password); nav(safeNext(params.get('next')), { replace: true }) }
    catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }

  return (
    <Shell title="Welcome back" subtitle={<>New here? <Link to="/register" className="font-medium text-brand-600 hover:underline">Create an account</Link></>}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <ErrorBanner message={error} />}
        <Field label="Email" htmlFor="email"><Input id="email" type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)} /></Field>
        <Field label="Password" htmlFor="password"><Input id="password" type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></Field>
        <Button type="submit" className="w-full" loading={busy} disabled={!email || !password}>Sign in</Button>
      </form>
    </Shell>
  )
}

export function passwordProblem(pw: string): string | null {
  if (pw.length < 8) return 'Use at least 8 characters.'
  if (pw.toLowerCase() === pw || pw.toUpperCase() === pw || !/\d/.test(pw)) return 'Use upper- and lowercase letters and at least one number.'
  return null
}

export function Register() {
  const { register } = useAuth()
  const nav = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [touched, setTouched] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pwError = passwordProblem(password)
  const emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setTouched(true)
    if (pwError || !emailOk) return
    setError('')
    setBusy(true)
    sessionStorage.setItem('postAuth', '/profile?welcome=1')
    try { await register(email.trim(), password, name.trim()); nav('/profile?welcome=1', { replace: true }) }
    catch (err) { sessionStorage.removeItem('postAuth'); setError((err as Error).message) }
    finally { setBusy(false) }
  }

  return (
    <Shell title="Create your account" subtitle={<>Already have one? <Link to="/login" className="font-medium text-brand-600 hover:underline">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <ErrorBanner message={error} />}
        <Field label="Full name" htmlFor="name"><Input id="name" autoComplete="name" value={name} maxLength={120} onChange={e => setName(e.target.value)} /></Field>
        <Field label="Email" htmlFor="email" error={touched && !emailOk ? 'Enter a valid email address.' : undefined}>
          <Input id="email" type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" htmlFor="password" hint="8+ characters with upper- and lowercase letters and a number." error={touched && pwError ? pwError : undefined}>
          <Input id="password" type="password" autoComplete="new-password" required value={password} maxLength={128} onChange={e => setPassword(e.target.value)} />
        </Field>
        <Button type="submit" className="w-full" loading={busy}>Create account</Button>
      </form>
    </Shell>
  )
}
