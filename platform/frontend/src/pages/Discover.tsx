import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { BookmarkPlus, Check, ChevronLeft, ChevronRight, EyeOff, Link2, MapPin, RefreshCw, Search, SlidersHorizontal, Sparkles, X } from 'lucide-react'
import { api, qs } from '../api'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, EmptyState, ErrorBanner, Field, Input, Modal, ScoreBadge, Select, Spinner, STATUS_STYLE, timeAgo, useToast } from '../components/ui'
import { useApi, useDebounced } from '../hooks'
import type { DiscoveryRun, Internship, InternshipDetail, Page } from '../types'

const FILTER_KEYS = ['q', 'company', 'location', 'role', 'skill', 'remote', 'term', 'posted_within', 'min_score', 'sort', 'page'] as const

export default function Discover() {
  const [params, setParams] = useSearchParams()
  const toast = useToast()
  const nav = useNavigate()
  const get = (k: string) => params.get(k) ?? ''
  const [q, setQ] = useState(get('q'))
  const [company, setCompany] = useState(get('company'))
  const [location, setLocation] = useState(get('location'))
  const [skill, setSkill] = useState(get('skill'))
  const [showFilters, setShowFilters] = useState(false)
  const [addOpen, setAddOpen] = useState(false)
  const dq = useDebounced(q), dCompany = useDebounced(company), dLocation = useDebounced(location), dSkill = useDebounced(skill)

  const set = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) v ? next.set(k, v) : next.delete(k)
    if (!('page' in patch)) next.delete('page')
    setParams(next, { replace: true })
  }
  useEffect(() => {
    if (dq !== get('q') || dCompany !== get('company') || dLocation !== get('location') || dSkill !== get('skill'))
      set({ q: dq, company: dCompany, location: dLocation, skill: dSkill })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dq, dCompany, dLocation, dSkill])

  const query = Object.fromEntries(FILTER_KEYS.map(k => [k, get(k)]))
  const { data, error, loading, reload, setData } = useApi<Page<Internship>>(`/api/internships${qs({ ...query, sort: query.sort || 'match', page_size: 20 })}`)
  const facets = useApi<{ total: number; terms: string[]; roles: string[] }>('/api/internships/facets')
  const status = useApi<{ last_run: DiscoveryRun | null; active_internships: number }>('/api/discovery/status')
  const running = status.data?.last_run?.status === 'running'

  useEffect(() => {
    if (!running) return
    const t = setInterval(async () => {
      await status.reload(true)
    }, 4000)
    return () => clearInterval(t)
  }, [running]) // eslint-disable-line react-hooks/exhaustive-deps
  const [wasRunning, setWasRunning] = useState(false)
  useEffect(() => {
    if (running) setWasRunning(true)
    else if (wasRunning) { setWasRunning(false); reload(); facets.reload(true); toast('success', 'Internship lists refreshed.') }
  }, [running]) // eslint-disable-line react-hooks/exhaustive-deps

  const refresh = async () => {
    try {
      const r = await api<{ started: boolean; message: string }>('/api/discovery/run', { method: 'POST' })
      toast('success', r.message)
      setTimeout(() => status.reload(true), 800)
    } catch (e) { toast('error', (e as Error).message) }
  }

  const patchItem = (id: number, patch: Partial<Internship>) => setData(d => d && { ...d, items: d.items.map(i => i.id === id ? { ...i, ...patch } : i) })
  const save = async (it: Internship) => {
    try {
      const a = await api<{ id: number; status: 'saved' }>('/api/applications', { body: { internship_id: it.id } })
      patchItem(it.id, { application: { id: a.id, status: 'saved' } })
      toast('success', `Saved ${it.title} to your applications.`)
    } catch (e) { toast('error', (e as Error).message) }
  }
  const hide = async (it: Internship) => {
    try {
      await api(`/api/internships/${it.id}/hide`, { method: 'POST' })
      setData(d => d && { ...d, items: d.items.filter(i => i.id !== it.id), total: d.total - 1 })
      toast('success', 'Hidden. It won’t show up in Discover again.')
    } catch (e) { toast('error', (e as Error).message) }
  }

  const activeFilters = FILTER_KEYS.filter(k => !['sort', 'page'].includes(k) && get(k)).length
  const page = Number(get('page') || 1)

  const filters = (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-1">
      <Field label="Company" htmlFor="f-company"><Input id="f-company" value={company} onChange={e => setCompany(e.target.value)} placeholder="e.g. Stripe" /></Field>
      <Field label="Location" htmlFor="f-location"><Input id="f-location" value={location} onChange={e => setLocation(e.target.value)} placeholder="City, state code or Remote" /></Field>
      <Field label="Skill" htmlFor="f-skill"><Input id="f-skill" value={skill} onChange={e => setSkill(e.target.value)} placeholder="e.g. Python" /></Field>
      <Field label="Role type" htmlFor="f-role">
        <Select id="f-role" value={get('role')} onChange={e => set({ role: e.target.value })}>
          <option value="">Any role</option>
          {(facets.data?.roles ?? ['software', 'data', 'hardware', 'product', 'quant']).map(r => <option key={r} value={r}>{r[0].toUpperCase() + r.slice(1)}</option>)}
        </Select>
      </Field>
      <Field label="Work mode" htmlFor="f-remote">
        <Select id="f-remote" value={get('remote')} onChange={e => set({ remote: e.target.value })}>
          <option value="">Remote or on-site</option><option value="true">Remote only</option><option value="false">On-site / hybrid</option>
        </Select>
      </Field>
      <Field label="Term" htmlFor="f-term">
        <Select id="f-term" value={get('term')} onChange={e => set({ term: e.target.value })}>
          <option value="">Any term</option>
          {(facets.data?.terms ?? []).map(t => <option key={t} value={t}>{t}</option>)}
        </Select>
      </Field>
      <Field label="Posted" htmlFor="f-posted">
        <Select id="f-posted" value={get('posted_within')} onChange={e => set({ posted_within: e.target.value })}>
          <option value="">Any time</option><option value="1">Last 24 hours</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option>
        </Select>
      </Field>
      <Field label={`Minimum match: ${get('min_score') || 0}`} htmlFor="f-score">
        <input id="f-score" type="range" min={0} max={90} step={10} value={get('min_score') || 0} onChange={e => set({ min_score: e.target.value === '0' ? '' : e.target.value })} className="w-full accent-brand-600" />
      </Field>
      {activeFilters > 0 && <Button variant="ghost" size="sm" icon={<X className="h-4 w-4" />} onClick={() => { setQ(''); setCompany(''); setLocation(''); setSkill(''); setParams({}, { replace: true }) }}>Clear filters</Button>}
    </div>
  )

  return (
    <div>
      <PageHeader title="Discover internships"
        subtitle={status.data ? `${status.data.active_internships.toLocaleString()} open internships · ${running ? 'refreshing now…' : status.data.last_run ? `updated ${timeAgo(status.data.last_run.finished_at ?? status.data.last_run.started_at)}` : 'not loaded yet'}` : undefined}
        actions={<>
          <Button variant="secondary" icon={<Link2 className="h-4 w-4" />} onClick={() => setAddOpen(true)}>Add by link</Button>
          <Button variant="secondary" icon={<RefreshCw className={running ? 'h-4 w-4 animate-spin' : 'h-4 w-4'} />} onClick={refresh} disabled={running}>{running ? 'Refreshing…' : 'Refresh lists'}</Button>
        </>} />

      {status.data?.last_run?.errors?.length ? (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          Some lists couldn’t be loaded last time: {status.data.last_run.errors.map(e => e.source.replace('https://github.com/', '')).join(', ')}. Results from the others are shown.
        </div>
      ) : null}

      <div className="mb-4 flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input value={q} onChange={e => setQ(e.target.value)} placeholder="Search titles and companies" className="pl-9" aria-label="Search" />
        </div>
        <div className="flex gap-2">
          <Select value={get('sort') || 'match'} onChange={e => set({ sort: e.target.value })} aria-label="Sort" className="sm:w-44">
            <option value="match">Best match</option><option value="newest">Newest</option><option value="company">Company A–Z</option>
          </Select>
          <Button variant="secondary" className="lg:hidden" icon={<SlidersHorizontal className="h-4 w-4" />} onClick={() => setShowFilters(v => !v)}>
            Filters{activeFilters ? ` (${activeFilters})` : ''}
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[16rem_1fr]">
        <aside className={showFilters ? 'block' : 'hidden lg:block'}><Card className="p-4 lg:sticky lg:top-20">{filters}</Card></aside>
        <section aria-live="polite">
          {error ? <ErrorBanner message={error} onRetry={() => reload()} /> : loading && !data ? <Spinner label="Finding internships…" /> : !data || data.items.length === 0 ? (
            <Card>
              <EmptyState icon={<Search className="h-5 w-5" />}
                title={status.data?.active_internships === 0 ? 'No internships loaded yet' : 'No internships match these filters'}
                body={status.data?.active_internships === 0 ? 'Load the latest lists to get started. It takes about a minute.' : 'Try removing a filter or lowering the minimum match.'}
                action={status.data?.active_internships === 0 ? <Button onClick={refresh} loading={running}>Load internships</Button> : undefined} />
            </Card>
          ) : (
            <>
              <p className="mb-3 text-sm text-slate-500">{data.total.toLocaleString()} result{data.total === 1 ? '' : 's'}{loading ? ' · updating…' : ''}</p>
              <ul className="space-y-3">
                {data.items.map(it => (
                  <li key={it.id}>
                    <Card className="p-4 transition hover:border-brand-200">
                      <div className="flex gap-4">
                        <ScoreBadge score={it.score ?? 0} />
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="min-w-0">
                              <Link to={`/internships/${it.id}`} className="font-semibold text-slate-900 hover:text-brand-700">{it.title}</Link>
                              <div className="text-sm text-slate-600">{it.company}</div>
                            </div>
                            {it.ai_score != null && <Badge tone="brand"><Sparkles className="h-3 w-3" />AI {it.ai_score}</Badge>}
                          </div>
                          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                            <span className="inline-flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{it.is_remote ? 'Remote' : ''}{it.is_remote && it.locations.length ? ' · ' : ''}{it.locations.slice(0, 3).join(' · ') || (it.is_remote ? '' : 'Not listed')}{it.locations.length > 3 ? ` +${it.locations.length - 3}` : ''}</span>
                            {it.terms.slice(0, 2).map(t => <Badge key={t}>{t}</Badge>)}
                            {it.role_kinds.filter(k => k !== 'other').map(k => <Badge key={k} tone="blue">{k}</Badge>)}
                            {it.date_posted && <span>Posted {timeAgo(it.date_posted)}</span>}
                          </div>
                          {(it.reasons?.length || it.concerns?.length) ? (
                            <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
                              {it.reasons?.slice(0, 3).map(r => <span key={r} className="inline-flex items-center gap-1 text-emerald-700"><Check className="h-3 w-3" />{r}</span>)}
                              {it.concerns?.slice(0, 2).map(c => <span key={c} className="text-amber-700">· {c}</span>)}
                            </div>
                          ) : null}
                          <div className="mt-3 flex flex-wrap gap-2">
                            {it.application ? (
                              <Link to={`/applications/${it.application.id}`}><Badge tone={STATUS_STYLE[it.application.status].tone}>{STATUS_STYLE[it.application.status].label}</Badge></Link>
                            ) : <Button size="sm" variant="secondary" icon={<BookmarkPlus className="h-4 w-4" />} onClick={() => save(it)}>Save</Button>}
                            <Button size="sm" variant="ghost" onClick={() => nav(`/internships/${it.id}`)}>Details & AI review</Button>
                            <Button size="sm" variant="ghost" icon={<EyeOff className="h-4 w-4" />} onClick={() => hide(it)} aria-label={`Hide ${it.title}`}>Hide</Button>
                          </div>
                        </div>
                      </div>
                    </Card>
                  </li>
                ))}
              </ul>
              {data.pages > 1 && (
                <nav className="mt-6 flex items-center justify-between" aria-label="Pagination">
                  <Button variant="secondary" size="sm" icon={<ChevronLeft className="h-4 w-4" />} disabled={page <= 1} onClick={() => { set({ page: String(page - 1) }); window.scrollTo(0, 0) }}>Previous</Button>
                  <span className="text-sm text-slate-500">Page {page} of {data.pages}</span>
                  <Button variant="secondary" size="sm" disabled={page >= data.pages} onClick={() => { set({ page: String(page + 1) }); window.scrollTo(0, 0) }}>Next<ChevronRight className="h-4 w-4" /></Button>
                </nav>
              )}
            </>
          )}
        </section>
      </div>
      <AddByLink open={addOpen} onClose={() => setAddOpen(false)} onAdded={id => nav(`/internships/${id}`)} />
    </div>
  )
}

function AddByLink({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: (id: number) => void }) {
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async () => {
    setError('')
    if (!/^https?:\/\/\S+\.\S+/.test(url.trim())) { setError('Paste a full link starting with https://'); return }
    setBusy(true)
    try { const it = await api<InternshipDetail>('/api/internships/from-url', { body: { url: url.trim() } }); onClose(); setUrl(''); onAdded(it.id) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Modal open={open} onClose={onClose} title="Add an internship by link"
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={busy}>Add internship</Button></>}>
      <div className="space-y-3">
        <p className="text-sm text-slate-600">Paste the employer’s posting link (Greenhouse, Lever, Ashby, Workday, SmartRecruiters and more). We read its public job data.</p>
        {error && <ErrorBanner message={error} />}
        <Input value={url} onChange={e => setUrl(e.target.value)} placeholder="https://job-boards.greenhouse.io/company/jobs/123" onKeyDown={e => e.key === 'Enter' && submit()} aria-label="Posting link" />
      </div>
    </Modal>
  )
}
