import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Briefcase, Download, Plus, Search } from 'lucide-react'
import { api, qs } from '../api'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, cx, EmptyState, ErrorBanner, Field, Input, Modal, Select, Spinner, STATUS_STYLE, timeAgo, useToast } from '../components/ui'
import { useApi, useDebounced } from '../hooks'
import { STATUSES, type Application, type AppStatus } from '../types'

export default function Applications() {
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const [q, setQ] = useState('')
  const dq = useDebounced(q)
  const toast = useToast()
  const [addOpen, setAddOpen] = useState(false)
  const list = useApi<{ items: Application[] }>(`/api/applications${qs({ status, q: dq })}`)
  const stats = useApi<{ by_status: Record<AppStatus, number>; total: number }>('/api/applications/stats')

  const changeStatus = async (a: Application, s: AppStatus) => {
    try {
      const updated = await api<Application>(`/api/applications/${a.id}`, { method: 'PATCH', body: { status: s } })
      list.setData(d => d && { items: status && status !== s ? d.items.filter(x => x.id !== a.id) : d.items.map(x => x.id === a.id ? updated : x) })
      stats.reload(true)
      toast('success', `${a.company}: ${STATUS_STYLE[s].label}`)
    } catch (e) { toast('error', (e as Error).message) }
  }

  return (
    <div>
      <PageHeader title="Applications" subtitle="Track every application from saved to offer."
        actions={<>
          <a href="/api/applications/export.csv" className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50"><Download className="h-4 w-4" />Export CSV</a>
          <Button icon={<Plus className="h-4 w-4" />} onClick={() => setAddOpen(true)}>Add manually</Button>
        </>} />

      <div className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
        {['', ...STATUSES].map(s => (
          <button key={s || 'all'} role="tab" aria-selected={status === s} onClick={() => setParams(s ? { status: s } : {}, { replace: true })}
            className={cx('whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium', status === s ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800')}>
            {s ? STATUS_STYLE[s].label : 'All'} <span className="ml-1 text-xs text-slate-400">{s ? stats.data?.by_status[s as AppStatus] ?? 0 : stats.data?.total ?? 0}</span>
          </button>
        ))}
      </div>

      <div className="relative mb-4 max-w-md">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <Input value={q} onChange={e => setQ(e.target.value)} placeholder="Search company or role" className="pl-9" aria-label="Search applications" />
      </div>

      {list.error ? <ErrorBanner message={list.error} onRetry={() => list.reload()} /> : list.loading && !list.data ? <Spinner /> : !list.data?.items.length ? (
        <Card><EmptyState icon={<Briefcase className="h-5 w-5" />} title={status || dq ? 'Nothing here' : 'No applications yet'}
          body={status || dq ? 'No applications match this view.' : 'Save internships from Discover, or add one you found elsewhere.'}
          action={!status && !dq ? <Link to="/discover" className="text-sm font-medium text-brand-600">Browse internships</Link> : undefined} /></Card>
      ) : (
        <Card className="divide-y divide-slate-100">
          {list.data.items.map(a => (
            <div key={a.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
              <Link to={`/applications/${a.id}`} className="min-w-0 flex-1">
                <div className="truncate font-medium text-slate-900 hover:text-brand-700">{a.title}</div>
                <div className="truncate text-sm text-slate-500">{a.company}{a.location ? ` · ${a.location}` : ''}</div>
                <div className="mt-1 flex flex-wrap gap-2 text-xs text-slate-400">
                  <span>Updated {timeAgo(a.updated_at)}</span>
                  {a.draft_state === 'draft' && <Badge tone="amber">Draft needs review</Badge>}
                  {a.draft_state === 'approved' && <Badge tone="green">Draft approved</Badge>}
                  {a.follow_up_date && <span>Follow up {new Date(a.follow_up_date + 'T00:00').toLocaleDateString()}</span>}
                </div>
              </Link>
              <Select value={a.status} onChange={e => changeStatus(a, e.target.value as AppStatus)} className="sm:w-44" aria-label={`Status for ${a.title}`}>
                {STATUSES.map(s => <option key={s} value={s}>{STATUS_STYLE[s].label}</option>)}
              </Select>
            </div>
          ))}
        </Card>
      )}
      <AddManual open={addOpen} onClose={() => setAddOpen(false)} onAdded={() => { list.reload(true); stats.reload(true) }} />
    </div>
  )
}

function AddManual({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const toast = useToast()
  const [f, setF] = useState({ company: '', title: '', url: '', location: '', status: 'saved' as AppStatus })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setError('')
    if (!f.company.trim() || !f.title.trim()) { setError('Company and role are required.'); return }
    if (f.url && !/^https?:\/\//.test(f.url)) { setError('The link must start with https://'); return }
    setBusy(true)
    try { await api('/api/applications', { body: f }); toast('success', 'Application added.'); onAdded(); onClose(); setF({ company: '', title: '', url: '', location: '', status: 'saved' }) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Modal open={open} onClose={onClose} title="Add an application" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={busy}>Add</Button></>}>
      <div className="space-y-3">
        {error && <ErrorBanner message={error} />}
        <Field label="Company" htmlFor="m-company"><Input id="m-company" value={f.company} maxLength={255} onChange={e => setF({ ...f, company: e.target.value })} /></Field>
        <Field label="Role" htmlFor="m-title"><Input id="m-title" value={f.title} maxLength={500} onChange={e => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Posting link (optional)" htmlFor="m-url"><Input id="m-url" value={f.url} onChange={e => setF({ ...f, url: e.target.value })} placeholder="https://" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Location" htmlFor="m-loc"><Input id="m-loc" value={f.location} onChange={e => setF({ ...f, location: e.target.value })} /></Field>
          <Field label="Status" htmlFor="m-status"><Select id="m-status" value={f.status} onChange={e => setF({ ...f, status: e.target.value as AppStatus })}>{STATUSES.map(s => <option key={s} value={s}>{STATUS_STYLE[s].label}</option>)}</Select></Field>
        </div>
      </div>
    </Modal>
  )
}
