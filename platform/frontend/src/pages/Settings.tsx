import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bell, Brain, Database, KeyRound, Trash2 } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, ErrorBanner, Field, Input, Modal, Spinner, useToast } from '../components/ui'
import { useApi } from '../hooks'
import type { Settings } from '../types'
import { passwordProblem } from './Auth'

function Section({ icon: Icon, title, children }: { icon: typeof Bell; title: string; children: React.ReactNode }) {
  return <Card className="p-5 sm:p-6"><h2 className="mb-4 flex items-center gap-2 font-semibold"><Icon className="h-4 w-4 text-slate-500" />{title}</h2>{children}</Card>
}

export default function SettingsPage() {
  const toast = useToast()
  const nav = useNavigate()
  const { refresh, logout } = useAuth()
  const { data, error, loading, reload, setData } = useApi<Settings>('/api/settings')
  const [s, setS] = useState<Settings | null>(null)
  const [saving, setSaving] = useState(false)
  const [pw, setPw] = useState({ current: '', next: '' })
  const [pwBusy, setPwBusy] = useState(false)
  const [pwError, setPwError] = useState('')
  const [delOpen, setDelOpen] = useState(false)
  const [delPw, setDelPw] = useState('')
  const [delError, setDelError] = useState('')

  useEffect(() => { if (data) setS(data) }, [data])
  if (loading && !s) return <Spinner />
  if (error) return <ErrorBanner message={error} onRetry={() => reload()} />
  if (!s) return null

  const save = async () => {
    setSaving(true)
    try { const r = await api<Settings>('/api/settings', { method: 'PUT', body: { name: s.name, notify_in_app: s.notify_in_app, notify_email: s.notify_email, notify_min_score: s.notify_min_score } }); setData(r); refresh(); toast('success', 'Settings saved.') }
    catch (e) { toast('error', (e as Error).message) } finally { setSaving(false) }
  }
  const changePw = async () => {
    setPwError('')
    const problem = passwordProblem(pw.next)
    if (problem) { setPwError(problem); return }
    setPwBusy(true)
    try { await api('/api/auth/change-password', { body: { current_password: pw.current, new_password: pw.next } }); setPw({ current: '', next: '' }); toast('success', 'Password changed. Other sessions were signed out.') }
    catch (e) { setPwError((e as Error).message) } finally { setPwBusy(false) }
  }
  const deleteAccount = async () => {
    setDelError('')
    try { await api('/api/auth/account', { method: 'DELETE', body: { password: delPw } }); await logout(); nav('/') }
    catch (e) { setDelError((e as Error).message) }
  }
  const dirty = JSON.stringify(s) !== JSON.stringify(data)

  return (
    <div className="space-y-6">
      <PageHeader title="Settings" subtitle="Account, notifications and your data." />

      <Section icon={Bell} title="Account & notifications">
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Name" htmlFor="s-name"><Input id="s-name" value={s.name} maxLength={120} onChange={e => setS({ ...s, name: e.target.value })} /></Field>
            <Field label="Email" htmlFor="s-email" hint="Contact support to change your sign-in email."><Input id="s-email" value={s.email} disabled /></Field>
          </div>
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" checked={s.notify_in_app} onChange={e => setS({ ...s, notify_in_app: e.target.checked })} className="mt-0.5 h-4 w-4 accent-brand-600" />
            <span><span className="font-medium">In-app alerts for new matches</span><span className="block text-slate-500">When the lists refresh, we notify you about new postings above your threshold.</span></span>
          </label>
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" checked={s.notify_email} disabled={!s.email_available} onChange={e => setS({ ...s, notify_email: e.target.checked })} className="mt-0.5 h-4 w-4 accent-brand-600" />
            <span><span className="font-medium">Email digest of new matches</span><span className="block text-slate-500">{s.email_available ? 'Sent after each refresh that finds matches.' : 'Email isn’t configured on this server (SMTP settings).'}</span></span>
          </label>
          <Field label={`Alert threshold: ${s.notify_min_score}% match`} htmlFor="s-min">
            <input id="s-min" type="range" min={40} max={95} step={5} value={s.notify_min_score} onChange={e => setS({ ...s, notify_min_score: Number(e.target.value) })} className="w-full max-w-sm accent-brand-600" />
          </Field>
          <Button onClick={save} loading={saving} disabled={!dirty}>Save settings</Button>
        </div>
      </Section>

      <Section icon={Brain} title="AI">
        {s.ai_enabled ? (
          <p className="text-sm text-slate-600">AI features are on, using <Badge tone="brand">{s.ai_model}</Badge>. Resumes and postings are sent to Anthropic’s API only when you use an AI feature. Demographic answers are never sent.</p>
        ) : (
          <p className="text-sm text-slate-600">AI features are off on this server. An administrator can enable them by setting <code className="rounded bg-slate-100 px-1">ANTHROPIC_API_KEY</code>. Matching, tracking and resume parsing still work without it.</p>
        )}
      </Section>

      <Section icon={KeyRound} title="Change password">
        <div className="grid max-w-xl grid-cols-1 gap-4 sm:grid-cols-2">
          {pwError && <div className="sm:col-span-2"><ErrorBanner message={pwError} /></div>}
          <Field label="Current password" htmlFor="pw-cur"><Input id="pw-cur" type="password" autoComplete="current-password" value={pw.current} onChange={e => setPw({ ...pw, current: e.target.value })} /></Field>
          <Field label="New password" htmlFor="pw-new"><Input id="pw-new" type="password" autoComplete="new-password" value={pw.next} onChange={e => setPw({ ...pw, next: e.target.value })} /></Field>
        </div>
        <Button className="mt-4" variant="secondary" onClick={changePw} loading={pwBusy} disabled={!pw.current || !pw.next}>Change password</Button>
      </Section>

      <Section icon={Database} title="Your data">
        <div className="flex flex-wrap gap-2">
          <a href="/api/profile/export" className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Download profile (JSON)</a>
          <a href="/api/applications/export.csv" className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Download applications (CSV)</a>
        </div>
        <div className="mt-6 rounded-lg border border-red-200 p-4">
          <h3 className="font-medium text-red-700">Delete account</h3>
          <p className="mt-1 text-sm text-slate-600">Permanently deletes your profile, resume, applications and notifications.</p>
          <Button variant="danger" size="sm" className="mt-3" icon={<Trash2 className="h-4 w-4" />} onClick={() => setDelOpen(true)}>Delete my account</Button>
        </div>
      </Section>

      <Modal open={delOpen} onClose={() => setDelOpen(false)} title="Delete your account?"
        footer={<><Button variant="secondary" onClick={() => setDelOpen(false)}>Cancel</Button><Button variant="danger" disabled={!delPw} onClick={deleteAccount}>Delete permanently</Button></>}>
        <div className="space-y-3">
          <p className="text-sm text-slate-600">This permanently deletes everything and can’t be undone. Enter your password to confirm.</p>
          {delError && <ErrorBanner message={delError} />}
          <Input type="password" value={delPw} onChange={e => setDelPw(e.target.value)} aria-label="Password" autoComplete="current-password" />
        </div>
      </Modal>
    </div>
  )
}
