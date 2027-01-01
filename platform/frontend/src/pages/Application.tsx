import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Check, CheckCircle2, Copy, ExternalLink, FileSignature, Plus, Save, ShieldCheck, Sparkles, Trash2, X } from 'lucide-react'
import { api } from '../api'
import { useAuth } from '../auth'
import { Badge, Button, Card, ErrorBanner, Field, Input, Modal, Select, Spinner, STATUS_STYLE, Textarea, timeAgo, useToast } from '../components/ui'
import { useApi } from '../hooks'
import { STATUSES, type ApplicationDetail, type AppStatus } from '../types'

const hasPlaceholder = (s: string) => /\[[^\]]+\]/.test(s)

export default function ApplicationPage() {
  const { id } = useParams()
  const { user } = useAuth()
  const nav = useNavigate()
  const toast = useToast()
  const { data: app, setData, error, loading, reload } = useApi<ApplicationDetail>(`/api/applications/${id}`)
  const [notes, setNotes] = useState('')
  const [cover, setCover] = useState('')
  const [answers, setAnswers] = useState<{ question: string; answer: string }[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [genOpen, setGenOpen] = useState(false)
  const [confirmed, setConfirmed] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [appliedOpen, setAppliedOpen] = useState(false)
  const [tips, setTips] = useState<string[]>([])

  useEffect(() => {
    if (!app) return
    setNotes(app.notes); setCover(app.cover_letter); setAnswers(app.answers); setConfirmed(false)
  }, [app?.id, app?.updated_at]) // eslint-disable-line react-hooks/exhaustive-deps

  if (loading && !app) return <Spinner />
  if (error) return <ErrorBanner message={error} onRetry={() => reload()} />
  if (!app) return null

  const draftDirty = cover !== app.cover_letter || JSON.stringify(answers) !== JSON.stringify(app.answers)
  const placeholders = hasPlaceholder(cover) || answers.some(a => hasPlaceholder(a.answer))
  const applyUrl = app.internship?.apply_url || app.url

  const patch = async (body: Record<string, unknown>, done?: string, key = 'patch') => {
    setBusy(key)
    try { const r = await api<ApplicationDetail>(`/api/applications/${app.id}`, { method: 'PATCH', body }); setData({ ...app, ...r }); if (done) toast('success', done); return true }
    catch (e) { toast('error', (e as Error).message); return false } finally { setBusy(null) }
  }
  const post = async (path: string, body: unknown, key: string, done: string) => {
    setBusy(key)
    try { const r = await api<ApplicationDetail>(`/api/applications/${app.id}/${path}`, { body }); setData({ ...app, ...r }); toast('success', done); return r }
    catch (e) { toast('error', (e as Error).message); return null } finally { setBusy(null) }
  }
  const copy = async (text: string) => { try { await navigator.clipboard.writeText(text); toast('success', 'Copied to clipboard.') } catch { toast('error', 'Couldn’t copy. Select the text and copy it manually.') } }

  return (
    <div className="space-y-6">
      <Link to="/applications" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" />All applications</Link>

      <Card className="p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <h1 className="text-xl font-bold text-slate-900 sm:text-2xl">{app.title}</h1>
            <p className="mt-1 text-slate-600">{app.company}{app.location ? ` · ${app.location}` : ''}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Badge tone={STATUS_STYLE[app.status].tone}>{STATUS_STYLE[app.status].label}</Badge>
              {app.applied_at && <span className="text-xs text-slate-500">Applied {new Date(app.applied_at + 'Z').toLocaleDateString()}</span>}
              {app.internship_id && <Link to={`/internships/${app.internship_id}`} className="text-xs font-medium text-brand-600 hover:underline">View posting analysis</Link>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {applyUrl && <a href={applyUrl} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">Open application page <ExternalLink className="h-4 w-4" /></a>}
            <Button variant="ghost" size="sm" icon={<Trash2 className="h-4 w-4" />} onClick={() => setDeleteOpen(true)}>Delete</Button>
          </div>
        </div>
        <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Field label="Status" htmlFor="status">
            <Select id="status" value={app.status} disabled={busy === 'patch'} onChange={e => {
              const s = e.target.value as AppStatus
              if (s === 'applied' && app.status !== 'applied') setAppliedOpen(true)
              else patch({ status: s }, `Status: ${STATUS_STYLE[s].label}`)
            }}>{STATUSES.map(s => <option key={s} value={s}>{STATUS_STYLE[s].label}</option>)}</Select>
          </Field>
          <Field label="Follow-up date" htmlFor="follow">
            <Input id="follow" type="date" value={app.follow_up_date ?? ''} onChange={e => patch(e.target.value ? { follow_up_date: e.target.value } : { clear_follow_up: true }, 'Follow-up date saved.')} />
          </Field>
          <Field label="Posting link" htmlFor="url">
            <Input id="url" defaultValue={app.url} placeholder="https://" onBlur={e => e.target.value !== app.url && patch({ url: e.target.value.trim() }, 'Link saved.')} />
          </Field>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3">
              <div className="flex items-center gap-2">
                <h2 className="font-semibold">Application draft</h2>
                {app.draft_state === 'draft' && <Badge tone="amber">Needs your review</Badge>}
                {app.draft_state === 'approved' && <Badge tone="green"><Check className="h-3 w-3" />Approved {timeAgo(app.approved_at)}</Badge>}
              </div>
              <div className="flex gap-2">
                {app.draft_state !== 'none' && <Button size="sm" variant="ghost" icon={<X className="h-4 w-4" />} loading={busy === 'discard'} onClick={() => post('discard-draft', {}, 'discard', 'Draft discarded.')}>Discard</Button>}
                <Button size="sm" variant={app.draft_state === 'none' ? 'primary' : 'secondary'} icon={<Sparkles className="h-4 w-4" />} disabled={!user?.ai_enabled} onClick={() => setGenOpen(true)}>
                  {app.draft_state === 'none' ? 'Draft with Claude' : 'Regenerate'}
                </Button>
              </div>
            </div>
            <div className="space-y-5 p-5">
              {!user?.ai_enabled && <p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-600">AI drafting isn’t configured on this server. You can still write your cover letter and answers here and approve them.</p>}
              {busy === 'generate' ? <Spinner label="Claude is writing a draft from your profile…" /> : <>
                {tips.length > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                    <p className="font-medium">Before you approve</p>
                    <ul className="mt-1 list-disc pl-4">{tips.map(t => <li key={t}>{t}</li>)}</ul>
                  </div>
                )}
                <Field label="Cover letter" htmlFor="cover" hint={hasPlaceholder(cover) ? 'Fill in the [bracketed] placeholders before approving.' : undefined}>
                  <div className="relative">
                    <Textarea id="cover" rows={12} value={cover} onChange={e => setCover(e.target.value)} placeholder="Write or generate a cover letter…" maxLength={20000} />
                    {cover && <button onClick={() => copy(cover)} className="absolute right-2 top-2 rounded-md bg-white/90 p-1.5 text-slate-500 shadow-sm hover:text-slate-800" aria-label="Copy cover letter"><Copy className="h-4 w-4" /></button>}
                  </div>
                </Field>
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-medium text-slate-700">Answers to application questions</h3>
                    <Button size="sm" variant="ghost" icon={<Plus className="h-4 w-4" />} onClick={() => setAnswers([...answers, { question: '', answer: '' }])}>Add question</Button>
                  </div>
                  {answers.length === 0 && <p className="text-sm text-slate-500">{app.posting_questions.length ? `The posting asks ${app.posting_questions.length} written question(s). Generate a draft to answer them.` : 'No questions yet. Add the form’s questions to draft or store answers.'}</p>}
                  {answers.map((a, i) => (
                    <div key={i} className="space-y-2 rounded-lg border border-slate-200 p-3">
                      <div className="flex gap-2">
                        <Input value={a.question} onChange={e => setAnswers(answers.map((x, j) => j === i ? { ...x, question: e.target.value } : x))} placeholder="Question" aria-label={`Question ${i + 1}`} />
                        <button onClick={() => copy(a.answer)} className="rounded-md p-2 text-slate-400 hover:bg-slate-100" aria-label={`Copy answer ${i + 1}`}><Copy className="h-4 w-4" /></button>
                        <button onClick={() => setAnswers(answers.filter((_, j) => j !== i))} className="rounded-md p-2 text-slate-400 hover:bg-slate-100" aria-label={`Remove question ${i + 1}`}><Trash2 className="h-4 w-4" /></button>
                      </div>
                      <Textarea rows={4} value={a.answer} onChange={e => setAnswers(answers.map((x, j) => j === i ? { ...x, answer: e.target.value } : x))} placeholder="Answer" aria-label={`Answer ${i + 1}`} />
                    </div>
                  ))}
                </div>
                <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 pt-4">
                  <Button variant="secondary" icon={<Save className="h-4 w-4" />} disabled={!draftDirty} loading={busy === 'save'}
                    onClick={() => patch({ cover_letter: cover, answers }, 'Draft saved.', 'save')}>Save changes</Button>
                </div>
              </>}
            </div>
          </Card>

          {(app.draft_state !== 'none' || cover || answers.length > 0) && (
            <Card className="p-5">
              <h2 className="flex items-center gap-2 font-semibold"><FileSignature className="h-4 w-4 text-brand-600" />Review & approve</h2>
              <p className="mt-1 text-sm text-slate-600">Nothing is sent anywhere. Approving marks this draft as ready for you to use when you submit on the employer’s site.</p>
              {app.draft_state === 'approved' && !draftDirty ? (
                <p className="mt-3 flex items-center gap-2 text-sm font-medium text-emerald-700"><CheckCircle2 className="h-4 w-4" />Approved. Editing it again will ask for a new approval.</p>
              ) : (
                <div className="mt-4 space-y-3">
                  {draftDirty && <p className="text-sm text-amber-700">Save your changes first.</p>}
                  {placeholders && <p className="text-sm text-amber-700">Fill in the [bracketed] placeholders first.</p>}
                  <label className="flex items-start gap-2 text-sm text-slate-700">
                    <input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-brand-600" />
                    I read the whole draft and everything in it is true and accurate about me.
                  </label>
                  <Button icon={<ShieldCheck className="h-4 w-4" />} disabled={!confirmed || draftDirty || placeholders} loading={busy === 'approve'}
                    onClick={() => post('approve', { confirm: true }, 'approve', 'Draft approved.')}>Approve draft</Button>
                </div>
              )}
            </Card>
          )}
        </div>

        <div className="space-y-6">
          <Card className="p-5">
            <h2 className="font-semibold">Submit it yourself</h2>
            <ol className="mt-3 space-y-3 text-sm">
              {[
                { done: app.draft_state === 'approved' || (!cover && !answers.length), text: 'Review and approve your draft (if you use one).' },
                { done: ['applied', 'interviewing', 'offer', 'rejected'].includes(app.status), text: 'Open the application page and submit it on the employer’s site. Copy your answers from here, or let the AutoInternship Chrome extension fill the form.' },
                { done: !!app.applied_at, text: 'Mark it as applied to start tracking follow-ups.' },
              ].map((s, i) => (
                <li key={i} className="flex gap-3">
                  <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${s.done ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>{s.done ? <Check className="h-3.5 w-3.5" /> : i + 1}</span>
                  <span className="text-slate-700">{s.text}</span>
                </li>
              ))}
            </ol>
            {!app.applied_at && <Button className="mt-4 w-full" disabled={app.draft_state === 'draft'} onClick={() => setAppliedOpen(true)}>I submitted it</Button>}
            {app.draft_state === 'draft' && !app.applied_at && <p className="mt-2 text-xs text-slate-500">Approve or discard the draft first.</p>}
          </Card>

          <Card className="p-5">
            <Field label="Notes" htmlFor="notes">
              <Textarea id="notes" rows={5} value={notes} onChange={e => setNotes(e.target.value)} placeholder="Recruiter contacts, interview dates, thoughts…" maxLength={10000} />
            </Field>
            <Button size="sm" variant="secondary" className="mt-2" disabled={notes === app.notes} loading={busy === 'notes'} onClick={() => patch({ notes }, 'Notes saved.', 'notes')}>Save notes</Button>
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 font-semibold">Timeline</h2>
            <ol className="space-y-3 border-l border-slate-200 pl-4">
              {[...app.events].reverse().map((e, i) => (
                <li key={i} className="relative text-sm"><span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-brand-500" />
                  <div className="text-slate-700">{e.message}</div><div className="text-xs text-slate-400">{timeAgo(e.created_at)}</div></li>
              ))}
            </ol>
          </Card>
        </div>
      </div>

      <GenerateModal open={genOpen} onClose={() => setGenOpen(false)} postingQuestions={app.posting_questions}
        onGenerate={async body => { setGenOpen(false); const r = await post('draft', body, 'generate', 'Draft ready. Review it carefully.'); if (r) setTips(r.notes_for_candidate ?? []) }} />

      <Modal open={appliedOpen} onClose={() => setAppliedOpen(false)} title="Mark as applied?"
        footer={<><Button variant="secondary" onClick={() => setAppliedOpen(false)}>Not yet</Button>
          <Button loading={busy === 'patch'} onClick={async () => { if (await patch({ status: 'applied' }, 'Marked as applied. Follow-up reminder set for 2 weeks.')) setAppliedOpen(false) }}>Yes, I submitted it</Button></>}>
        <p className="text-sm text-slate-600">Confirm that you submitted this application on {app.company}’s site. AutoInternship never submits applications for you.</p>
      </Modal>

      <Modal open={deleteOpen} onClose={() => setDeleteOpen(false)} title="Delete this application?"
        footer={<><Button variant="secondary" onClick={() => setDeleteOpen(false)}>Cancel</Button>
          <Button variant="danger" onClick={async () => { try { await api(`/api/applications/${app.id}`, { method: 'DELETE' }); toast('success', 'Application deleted.'); nav('/applications') } catch (e) { toast('error', (e as Error).message) } }}>Delete</Button></>}>
        <p className="text-sm text-slate-600">This removes the application, its draft and notes from your tracker. The internship stays in Discover. This can’t be undone.</p>
      </Modal>
    </div>
  )
}

function GenerateModal({ open, onClose, postingQuestions, onGenerate }: { open: boolean; onClose: () => void; postingQuestions: string[]
  onGenerate: (b: { questions: string[]; include_posting_questions: boolean; tone: string; instructions: string }) => void }) {
  const [tone, setTone] = useState('professional')
  const [includePosting, setIncludePosting] = useState(true)
  const [extra, setExtra] = useState('')
  const [instructions, setInstructions] = useState('')
  return (
    <Modal open={open} onClose={onClose} title="Draft with Claude"
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button icon={<Sparkles className="h-4 w-4" />} onClick={() => onGenerate({ tone, include_posting_questions: includePosting, instructions,
          questions: extra.split('\n').map(s => s.trim()).filter(Boolean) })}>Generate draft</Button></>}>
      <div className="space-y-4">
        <p className="text-sm text-slate-600">Claude writes from your profile and resume only, and marks anything it can’t support as a [placeholder]. Regenerating replaces the current draft.</p>
        {postingQuestions.length > 0 && (
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={includePosting} onChange={e => setIncludePosting(e.target.checked)} className="mt-0.5 h-4 w-4 accent-brand-600" />
            <span>Answer the posting’s {postingQuestions.length} written question{postingQuestions.length > 1 ? 's' : ''}<span className="block text-xs text-slate-500">{postingQuestions.slice(0, 3).join(' · ')}{postingQuestions.length > 3 ? ' …' : ''}</span></span>
          </label>
        )}
        <Field label="Other questions (one per line)" htmlFor="g-q"><Textarea id="g-q" rows={3} value={extra} onChange={e => setExtra(e.target.value)} placeholder="Why do you want to work here?" /></Field>
        <Field label="Tone" htmlFor="g-tone">
          <Select id="g-tone" value={tone} onChange={e => setTone(e.target.value)}>
            <option value="professional">Professional</option><option value="enthusiastic">Enthusiastic</option><option value="concise">Concise</option><option value="conversational">Conversational</option>
          </Select>
        </Field>
        <Field label="Extra instructions (optional)" htmlFor="g-i"><Input id="g-i" value={instructions} maxLength={2000} onChange={e => setInstructions(e.target.value)} placeholder="Mention my robotics club project" /></Field>
      </div>
    </Modal>
  )
}
