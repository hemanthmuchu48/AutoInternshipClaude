import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, BookmarkPlus, Brain, Check, CircleDollarSign, Clock, ExternalLink, Eye, EyeOff, MapPin, RefreshCw, ShieldAlert, ShieldCheck, Sparkles } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { Badge, Button, Card, ErrorBanner, ScoreBadge, Spinner, STATUS_STYLE, timeAgo, useToast } from '../components/ui'
import { useApi } from '../hooks'
import type { InternshipDetail } from '../types'

function List({ items, icon }: { items: string[]; icon?: ReactNode }) {
  if (!items?.length) return <p className="text-sm text-slate-400">None listed.</p>
  return <ul className="space-y-1.5 text-sm text-slate-700">{items.map(i => <li key={i} className="flex gap-2">{icon ?? <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-slate-400" />}<span>{i}</span></li>)}</ul>
}

function Section({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <Card>
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-5 py-3"><h2 className="font-semibold">{title}</h2>{action}</div>
      <div className="p-5">{children}</div>
    </Card>
  )
}

export default function InternshipPage() {
  const { id } = useParams()
  const { user } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const { data: it, setData, error, loading, reload } = useApi<InternshipDetail>(`/api/internships/${id}`)
  const [busy, setBusy] = useState<string | null>(null)
  const aiOff = !user?.ai_enabled

  const act = async (key: string, path: string, done?: string) => {
    setBusy(key)
    try { setData(await api<InternshipDetail>(path, { method: 'POST' })); if (done) toast('success', done) }
    catch (e) { toast('error', (e as Error).message) } finally { setBusy(null) }
  }
  const track = async () => {
    if (!it) return
    setBusy('track')
    try {
      const a = await api<{ id: number }>('/api/applications', { body: { internship_id: it.id } })
      nav(`/applications/${a.id}`)
    } catch (e) { toast('error', (e as Error).message); setBusy(null) }
  }
  const toggleHide = async () => {
    if (!it) return
    try {
      await api(`/api/internships/${it.id}/hide`, { method: it.hidden ? 'DELETE' : 'POST' })
      setData({ ...it, hidden: !it.hidden })
      toast('success', it.hidden ? 'Shown in Discover again.' : 'Hidden from Discover.')
    } catch (e) { toast('error', (e as Error).message) }
  }

  if (loading && !it) return <Spinner label="Loading posting details…" />
  if (error) return <ErrorBanner message={error} onRetry={() => reload()} />
  if (!it) return null
  const d = it.details || {}
  const elig = it.eligibility

  return (
    <div className="space-y-6">
      <button onClick={() => nav(-1)} className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />Back</button>

      <Card className="p-5 sm:p-6">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-start">
          <ScoreBadge score={it.score ?? 0} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-bold text-slate-900 sm:text-2xl">{it.title}</h1>
              {!it.active && <Badge tone="red">Closed</Badge>}
            </div>
            <p className="mt-1 text-slate-600">{it.company}</p>
            <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-sm text-slate-500">
              <span className="inline-flex items-center gap-1"><MapPin className="h-4 w-4" />{[it.is_remote ? 'Remote' : '', ...it.locations].filter(Boolean).join(' · ') || d.location || 'Location not listed'}</span>
              {(d.pay || it.analysis?.pay) && <span className="inline-flex items-center gap-1"><CircleDollarSign className="h-4 w-4" />{d.pay || it.analysis?.pay}</span>}
              {d.deadline && <span className="inline-flex items-center gap-1"><Clock className="h-4 w-4" />Deadline {d.deadline}</span>}
              {it.date_posted && <span>Posted {timeAgo(it.date_posted)}</span>}
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {it.terms.map(t => <Badge key={t}>{t}</Badge>)}
              {it.role_kinds.filter(k => k !== 'other').map(k => <Badge key={k} tone="blue">{k}</Badge>)}
              {it.sponsorship && <Badge tone={/does not/i.test(it.sponsorship) ? 'amber' : 'slate'}>Sponsorship: {it.sponsorship}</Badge>}
              <span className="text-xs text-slate-400">Source: {it.sources.join(', ')}</span>
            </div>
          </div>
          <div className="flex flex-row flex-wrap gap-2 sm:flex-col">
            <a href={d.apply_url || it.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center justify-center gap-2 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-brand-700">
              Open posting <ExternalLink className="h-4 w-4" />
            </a>
            {it.application ? (
              <Link to={`/applications/${it.application.id}`} className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                {STATUS_STYLE[it.application.status].label} · view
              </Link>
            ) : <Button variant="secondary" icon={<BookmarkPlus className="h-4 w-4" />} loading={busy === 'track'} onClick={track}>Track & prepare</Button>}
            <Button variant="ghost" size="sm" icon={it.hidden ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />} onClick={toggleHide}>{it.hidden ? 'Unhide' : 'Hide'}</Button>
          </div>
        </div>
      </Card>

      {elig && elig.verdict !== 'ok' && (
        <div className={`flex gap-3 rounded-lg border p-4 text-sm ${elig.verdict === 'skip' ? 'border-red-200 bg-red-50 text-red-900' : 'border-amber-200 bg-amber-50 text-amber-900'}`}>
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <p className="font-semibold">{elig.verdict === 'skip' ? 'This posting may rule you out' : 'Check your eligibility'}</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">{elig.reasons.map(r => <li key={r}>{r}</li>)}</ul>
            <p className="mt-1 text-xs opacity-80">Based on your profile’s work authorization, degree and availability.</p>
          </div>
        </div>
      )}
      {elig?.verdict === 'ok' && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900"><ShieldCheck className="h-4 w-4" />No eligibility problems found in the posting for your profile.</div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Section title="Claude’s fit review" action={
            <Button size="sm" variant={it.ai_match ? 'secondary' : 'primary'} icon={<Brain className="h-4 w-4" />} disabled={aiOff} loading={busy === 'match'}
              onClick={() => act('match', `/api/internships/${it.id}/match`, 'Fit review ready.')}>{it.ai_match ? 'Re-run' : 'Review my fit'}</Button>}>
            {aiOff ? <p className="text-sm text-slate-500">AI is not configured on this server. The match score above uses your profile’s skills, role types, locations and term.</p>
              : busy === 'match' ? <Spinner label="Claude is comparing your profile with this posting…" />
              : it.ai_match ? (
                <div className="space-y-4">
                  <div className="flex items-center gap-4">
                    <ScoreBadge score={it.ai_match.score} label="AI fit" />
                    <div><Badge tone={it.ai_match.verdict === 'strong' || it.ai_match.verdict === 'good' ? 'green' : it.ai_match.verdict === 'fair' ? 'amber' : 'red'}>{it.ai_match.verdict} fit</Badge>
                      <p className="mt-1 text-sm text-slate-700">{it.ai_match.summary}</p></div>
                  </div>
                  {it.ai_match.stale && <p className="text-xs text-amber-700">Your profile changed since this review. Re-run it for an up-to-date view.</p>}
                  <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
                    <div><h3 className="mb-2 text-sm font-semibold text-emerald-700">Strengths</h3><List items={it.ai_match.strengths} icon={<Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />} /></div>
                    <div><h3 className="mb-2 text-sm font-semibold text-amber-700">Gaps</h3><List items={it.ai_match.gaps} icon={<AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />} /></div>
                  </div>
                  {it.ai_match.eligibility_risks.length > 0 && <div><h3 className="mb-2 text-sm font-semibold text-red-700">Eligibility risks</h3><List items={it.ai_match.eligibility_risks} /></div>}
                  <div><h3 className="mb-2 text-sm font-semibold">How to strengthen your application</h3><List items={it.ai_match.advice} /></div>
                  {it.ai_match.talking_points.length > 0 && <div><h3 className="mb-2 text-sm font-semibold">Talking points</h3><List items={it.ai_match.talking_points} /></div>}
                </div>
              ) : <p className="text-sm text-slate-500">Get a detailed assessment of how your resume and profile fit this role, what’s missing, and what to emphasize.</p>}
          </Section>

          <Section title="Role analysis" action={
            <Button size="sm" variant="secondary" icon={<Sparkles className="h-4 w-4" />} disabled={aiOff || !it.description} loading={busy === 'analyze'}
              onClick={() => act('analyze', `/api/internships/${it.id}/analyze${it.analysis ? '?force=true' : ''}`, 'Analysis ready.')}>{it.analysis ? 'Re-analyze' : 'Analyze with Claude'}</Button>}>
            {busy === 'analyze' ? <Spinner label="Claude is reading the posting…" /> : it.analysis ? (
              <div className="space-y-4">
                <p className="text-sm text-slate-700">{it.analysis.summary}</p>
                <div>
                  <h3 className="mb-2 text-sm font-semibold">Required skills</h3>
                  <div className="flex flex-wrap gap-1.5">{it.analysis.required_skills.map(s => <Badge key={s} tone="brand">{s}</Badge>)}</div>
                </div>
                {it.analysis.preferred_skills.length > 0 && <div><h3 className="mb-2 text-sm font-semibold">Nice to have</h3><div className="flex flex-wrap gap-1.5">{it.analysis.preferred_skills.map(s => <Badge key={s}>{s}</Badge>)}</div></div>}
                <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
                  <div><h3 className="mb-2 text-sm font-semibold">Responsibilities</h3><List items={it.analysis.responsibilities} /></div>
                  <div><h3 className="mb-2 text-sm font-semibold">Qualifications</h3><List items={it.analysis.qualifications} /></div>
                </div>
                {it.analysis.eligibility_notes.length > 0 && <div><h3 className="mb-2 text-sm font-semibold">Eligibility notes</h3><List items={it.analysis.eligibility_notes} /></div>}
                {it.analysis.tips.length > 0 && <div><h3 className="mb-2 text-sm font-semibold">What to emphasize</h3><List items={it.analysis.tips} /></div>}
              </div>
            ) : <p className="text-sm text-slate-500">{aiOff ? 'AI is not configured on this server.' : it.description ? 'Have Claude break down the requirements, responsibilities and eligibility rules.' : 'Analysis needs the posting’s description, which isn’t available for this site.'}</p>}
          </Section>

          <Section title="Job description" action={
            <Button size="sm" variant="ghost" icon={<RefreshCw className="h-4 w-4" />} loading={busy === 'refresh'} onClick={() => act('refresh', `/api/internships/${it.id}/refresh`, 'Posting refreshed.')}>Refresh</Button>}>
            {it.description ? <div className="prose-posting max-h-[36rem] overflow-y-auto text-sm text-slate-700">{it.description}</div> : (
              <div className="text-sm text-slate-600">
                <p>{it.fetch_error || 'The description hasn’t been loaded yet.'}</p>
                <a href={it.url} target="_blank" rel="noopener noreferrer" className="mt-2 inline-flex items-center gap-1 font-medium text-brand-600 hover:underline">Read it on the employer’s site <ExternalLink className="h-3.5 w-3.5" /></a>
              </div>
            )}
          </Section>
        </div>

        <div className="space-y-6">
          <Section title="Why this score">
            <div className="space-y-3 text-sm">
              {it.reasons?.length ? <List items={it.reasons} icon={<Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />} /> : <p className="text-slate-500">Add skills and role types to your profile for a sharper score.</p>}
              {it.concerns && it.concerns.length > 0 && <List items={it.concerns} icon={<AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />} />}
            </div>
          </Section>
          <Section title="Application questions">
            {d.questions?.length ? (
              <ul className="space-y-2 text-sm">
                {d.questions.map(q => <li key={q.label} className="text-slate-700">{q.label}{q.required && <span className="text-red-500"> *</span>} <span className="text-xs text-slate-400">({q.kind})</span></li>)}
              </ul>
            ) : <p className="text-sm text-slate-500">This site doesn’t publish its form. You’ll see the questions when you open the posting.</p>}
            {it.questions.length > 0 && <p className="mt-3 text-xs text-slate-500">Claude can draft answers to the {it.questions.length} written question{it.questions.length > 1 ? 's' : ''} when you track this internship.</p>}
          </Section>
        </div>
      </div>
    </div>
  )
}
