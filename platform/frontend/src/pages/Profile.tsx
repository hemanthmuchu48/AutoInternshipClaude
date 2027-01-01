import { useEffect, useRef, useState, type DragEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Download, FileText, GraduationCap, Plus, Save, Trash2, Upload } from 'lucide-react'
import { api } from '../api'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, cx, ErrorBanner, Field, Input, Select, Spinner, TagInput, Textarea, timeAgo, useToast } from '../components/ui'
import { useApi } from '../hooks'
import type { Profile, RoleKind } from '../types'

const SKILL_SUGGESTIONS = ['Python', 'Java', 'JavaScript', 'TypeScript', 'C++', 'C', 'C#', 'Go', 'Rust', 'SQL', 'React', 'Node.js', 'Django', 'FastAPI', 'AWS', 'GCP', 'Azure',
  'Docker', 'Kubernetes', 'Linux', 'Git', 'Machine Learning', 'Deep Learning', 'PyTorch', 'TensorFlow', 'Pandas', 'NumPy', 'Statistics', 'Data Analysis', 'Tableau',
  'Excel', 'Figma', 'Embedded Systems', 'FPGA', 'MATLAB', 'Algorithms', 'Data Structures', 'LLMs', 'NLP', 'Computer Vision']
const ROLES: { id: RoleKind; label: string }[] = [
  { id: 'software', label: 'Software engineering' }, { id: 'data', label: 'Data, AI & ML' }, { id: 'hardware', label: 'Hardware' },
  { id: 'product', label: 'Product management' }, { id: 'quant', label: 'Quant & trading' }]
const now = new Date()
const year = now.getFullYear()
// Month (1-12) each term ends; a term is offered until it is over.
const TERM_END: Record<string, number> = { Spring: 5, Summer: 8, Fall: 12, Winter: 12 }
const TERMS = [year, year + 1, year + 2]
  .flatMap(y => ['Spring', 'Summer', 'Fall', 'Winter'].map(s => ({ s, y })))
  .filter(({ s, y }) => y > year || TERM_END[s] >= now.getMonth() + 1)
  .map(({ s, y }) => `${s} ${y}`)

type Edu = { school: string; degree: string; major: string; gpa: string; start: string; end: string }
type Work = { company: string; title: string; location: string; start: string; end: string; bullets: string[] }
type Proj = { name: string; description: string; technologies: string[] }

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="font-semibold text-slate-900">{title}</h2>
      {description && <p className="mt-1 text-sm text-slate-500">{description}</p>}
      <div className="mt-5">{children}</div>
    </Card>
  )
}

export default function ProfilePage() {
  const toast = useToast()
  const [params] = useSearchParams()
  const { data, error, loading, reload, setData } = useApi<Profile>('/api/profile')
  const [p, setP] = useState<Profile | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [dirty, setDirty] = useState(false)

  useEffect(() => { if (data) { setP(structuredClone(data)); setDirty(false) } }, [data])
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  if (loading && !p) return <Spinner />
  if (error) return <ErrorBanner message={error} onRetry={() => reload()} />
  if (!p) return null

  const update = (patch: Partial<Profile>) => { setP({ ...p, ...patch }); setDirty(true) }
  const setField = (k: string, v: unknown) => update({ data: { ...p.data, [k]: v } })
  const d = p.data
  const edu: Edu[] = Array.isArray(d.education) ? d.education : []
  const work: Work[] = Array.isArray(d.work) ? d.work : []
  const projects: Proj[] = Array.isArray(d.projects) ? d.projects : []

  const save = async () => {
    setSaving(true); setSaveError('')
    const keep = ['firstName', 'lastName', 'preferredName', 'email', 'phone', 'city', 'state', 'country', 'linkedin', 'github', 'portfolio', 'website', 'summary',
      'education', 'work', 'projects', 'expectedGraduation', 'classStanding', 'relevantCoursework', 'availableFrom', 'availableUntil', 'workAuthorized',
      'needsSponsorship', 'workAuthDetails', 'willingToRelocate', 'writingStyle', 'skipCompanies']
    try {
      const r = await api<Profile>('/api/profile', { method: 'PUT', body: {
        data: Object.fromEntries(keep.filter(k => k in d).map(k => [k, d[k]])), skills: p.skills, interests: p.interests, role_types: p.role_types,
        preferred_locations: p.preferred_locations, remote_preference: p.remote_preference, target_term: p.target_term } })
      setData(r); toast('success', 'Profile saved.')
    } catch (e) { setSaveError((e as Error).message) } finally { setSaving(false) }
  }

  const text = (k: string, label: string, props: Record<string, unknown> = {}) => (
    <Field label={label} htmlFor={`p-${k}`}><Input id={`p-${k}`} value={d[k] ?? ''} onChange={e => setField(k, e.target.value)} {...props} /></Field>
  )

  return (
    <div className="pb-24">
      <PageHeader title="Profile & resume" subtitle="Your profile powers matching and every AI draft. Drafts only use what’s here."
        actions={<a href="/api/profile/export" className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50" title="profile.json for the AutoInternship Chrome extension"><Download className="h-4 w-4" />Export for extension</a>} />

      {params.get('welcome') && (
        <div className="mb-6 rounded-xl border border-brand-200 bg-brand-50 p-4 text-sm text-brand-900">
          <p className="font-semibold">Welcome! Start by uploading your resume.</p>
          <p className="mt-1">We’ll fill in your profile from it. Then pick the role types and locations you want, and head to Discover.</p>
        </div>
      )}

      <div className="mb-6 flex items-center gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex-1">
          <div className="flex items-center justify-between text-sm"><span className="font-medium">Profile strength</span><span className="font-semibold text-brand-700">{data!.completeness.percent}%</span></div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-brand-600 transition-all" style={{ width: `${data!.completeness.percent}%` }} /></div>
          {data!.completeness.missing.length > 0 && <p className="mt-2 text-xs text-slate-500">Missing: {data!.completeness.missing.join(', ')}</p>}
        </div>
      </div>

      <div className="space-y-6">
        <ResumeCard profile={data!} onChange={r => { setData(r) }} dirty={dirty} />

        <Section title="What you’re looking for" description="Used to score every internship in Discover and to choose your alerts.">
          <div className="space-y-5">
            <Field label="Role types">
              <div className="flex flex-wrap gap-2">
                {ROLES.map(r => {
                  const on = p.role_types.includes(r.id)
                  return <button key={r.id} type="button" aria-pressed={on} onClick={() => update({ role_types: on ? p.role_types.filter(x => x !== r.id) : [...p.role_types, r.id] })}
                    className={cx('rounded-full border px-3 py-1.5 text-sm font-medium transition', on ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:border-brand-300')}>{r.label}</button>
                })}
              </div>
            </Field>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Preferred locations" htmlFor="p-locs" hint="Cities or state codes, e.g. NYC, Seattle, CA. Press Enter to add.">
                <TagInput id="p-locs" value={p.preferred_locations} onChange={v => update({ preferred_locations: v })} placeholder="Add a location" suggestions={['NYC', 'San Francisco', 'Bay Area', 'Seattle', 'Boston', 'Chicago', 'Austin', 'Los Angeles', 'CA', 'NY', 'TX', 'WA']} />
              </Field>
              <div className="grid grid-cols-2 gap-4">
                <Field label="Work mode" htmlFor="p-remote">
                  <Select id="p-remote" value={p.remote_preference} onChange={e => update({ remote_preference: e.target.value as Profile['remote_preference'] })}>
                    <option value="any">Any</option><option value="remote">Remote only</option><option value="hybrid">Hybrid</option><option value="onsite">On-site</option>
                  </Select>
                </Field>
                <Field label="Target term" htmlFor="p-term">
                  <Select id="p-term" value={p.target_term} onChange={e => update({ target_term: e.target.value })}>
                    <option value="">Any</option>{(p.target_term && !TERMS.includes(p.target_term) ? [p.target_term, ...TERMS] : TERMS).map(t => <option key={t} value={t}>{t}</option>)}
                  </Select>
                </Field>
              </div>
            </div>
            <Field label="Skills" htmlFor="p-skills" hint="Programming languages, tools, methods. Press Enter or comma to add.">
              <TagInput id="p-skills" value={p.skills} onChange={v => update({ skills: v })} placeholder="Add a skill" suggestions={SKILL_SUGGESTIONS} />
            </Field>
            <Field label="Interests" htmlFor="p-int" hint="Industries or topics you care about (fintech, climate, robotics…).">
              <TagInput id="p-int" value={p.interests} onChange={v => update({ interests: v })} placeholder="Add an interest" />
            </Field>
            {text('skipCompanies', 'Companies to skip', { placeholder: 'Comma-separated' })}
          </div>
        </Section>

        <Section title="Personal details">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {text('firstName', 'First name', { autoComplete: 'given-name' })}
            {text('lastName', 'Last name', { autoComplete: 'family-name' })}
            {text('email', 'Email', { type: 'email', autoComplete: 'email' })}
            {text('phone', 'Phone', { type: 'tel', autoComplete: 'tel' })}
            {text('city', 'City')}
            <div className="grid grid-cols-2 gap-4">{text('state', 'State')}{text('country', 'Country')}</div>
            {text('linkedin', 'LinkedIn URL')}
            {text('github', 'GitHub URL')}
            {text('portfolio', 'Portfolio URL')}
            {text('website', 'Personal website')}
          </div>
          <div className="mt-4"><Field label="Summary" htmlFor="p-summary"><Textarea id="p-summary" rows={3} value={d.summary ?? ''} onChange={e => setField('summary', e.target.value)} maxLength={5000} /></Field></div>
        </Section>

        <Section title="Education">
          <div className="space-y-4">
            {edu.map((e, i) => (
              <div key={i} className="rounded-lg border border-slate-200 p-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {(['school', 'degree', 'major', 'gpa', 'start', 'end'] as const).map(k => (
                    <Field key={k} label={{ school: 'School', degree: 'Degree', major: 'Major', gpa: 'GPA', start: 'Start', end: 'End / expected' }[k]} htmlFor={`edu-${i}-${k}`}>
                      <Input id={`edu-${i}-${k}`} value={e[k] ?? ''} onChange={ev => setField('education', edu.map((x, j) => j === i ? { ...x, [k]: ev.target.value } : x))} />
                    </Field>
                  ))}
                </div>
                <Button variant="ghost" size="sm" className="mt-2" icon={<Trash2 className="h-4 w-4" />} onClick={() => setField('education', edu.filter((_, j) => j !== i))}>Remove</Button>
              </div>
            ))}
            <Button variant="secondary" size="sm" icon={<GraduationCap className="h-4 w-4" />} onClick={() => setField('education', [...edu, { school: '', degree: '', major: '', gpa: '', start: '', end: '' }])}>Add education</Button>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {text('expectedGraduation', 'Expected graduation', { placeholder: 'May 2028' })}
              <Field label="Class standing" htmlFor="p-cs">
                <Select id="p-cs" value={d.classStanding ?? ''} onChange={e => setField('classStanding', e.target.value)}>
                  <option value="">Select</option>{['Freshman', 'Sophomore', 'Junior', 'Senior', "Master's", 'PhD'].map(s => <option key={s}>{s}</option>)}
                </Select>
              </Field>
            </div>
            <Field label="Relevant coursework" htmlFor="p-cw"><Input id="p-cw" value={d.relevantCoursework ?? ''} onChange={e => setField('relevantCoursework', e.target.value)} /></Field>
          </div>
        </Section>

        <Section title="Experience">
          <div className="space-y-4">
            {work.map((w, i) => (
              <div key={i} className="rounded-lg border border-slate-200 p-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {(['company', 'title', 'location', 'start', 'end'] as const).map(k => (
                    <Field key={k} label={k[0].toUpperCase() + k.slice(1)} htmlFor={`w-${i}-${k}`}>
                      <Input id={`w-${i}-${k}`} value={w[k] ?? ''} onChange={ev => setField('work', work.map((x, j) => j === i ? { ...x, [k]: ev.target.value } : x))} />
                    </Field>
                  ))}
                </div>
                <div className="mt-3"><Field label="What you did (one per line)" htmlFor={`w-${i}-b`}>
                  <Textarea id={`w-${i}-b`} rows={3} value={(w.bullets ?? []).join('\n')} onChange={ev => setField('work', work.map((x, j) => j === i ? { ...x, bullets: ev.target.value.split('\n') } : x))} />
                </Field></div>
                <Button variant="ghost" size="sm" className="mt-2" icon={<Trash2 className="h-4 w-4" />} onClick={() => setField('work', work.filter((_, j) => j !== i))}>Remove</Button>
              </div>
            ))}
            <Button variant="secondary" size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setField('work', [...work, { company: '', title: '', location: '', start: '', end: '', bullets: [] }])}>Add experience</Button>
          </div>
        </Section>

        <Section title="Projects">
          <div className="space-y-4">
            {projects.map((pr, i) => (
              <div key={i} className="rounded-lg border border-slate-200 p-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <Field label="Name" htmlFor={`pr-${i}-n`}><Input id={`pr-${i}-n`} value={pr.name ?? ''} onChange={ev => setField('projects', projects.map((x, j) => j === i ? { ...x, name: ev.target.value } : x))} /></Field>
                  <Field label="Technologies (comma-separated)" htmlFor={`pr-${i}-t`}><Input id={`pr-${i}-t`} value={(pr.technologies ?? []).join(', ')} onChange={ev => setField('projects', projects.map((x, j) => j === i ? { ...x, technologies: ev.target.value.split(',').map(s => s.trim()) } : x))} /></Field>
                </div>
                <div className="mt-3"><Field label="Description" htmlFor={`pr-${i}-d`}><Textarea id={`pr-${i}-d`} rows={2} value={pr.description ?? ''} onChange={ev => setField('projects', projects.map((x, j) => j === i ? { ...x, description: ev.target.value } : x))} /></Field></div>
                <Button variant="ghost" size="sm" className="mt-2" icon={<Trash2 className="h-4 w-4" />} onClick={() => setField('projects', projects.filter((_, j) => j !== i))}>Remove</Button>
              </div>
            ))}
            <Button variant="secondary" size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setField('projects', [...projects, { name: '', description: '', technologies: [] }])}>Add project</Button>
          </div>
        </Section>

        <Section title="Work authorization & availability" description="Used to flag postings that may rule you out. Never shared with AI drafts beyond what’s needed.">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Authorized to work in the U.S.?" htmlFor="p-auth">
              <Select id="p-auth" value={d.workAuthorized ?? ''} onChange={e => setField('workAuthorized', e.target.value)}><option value="">Select</option><option value="yes">Yes</option><option value="no">No</option></Select>
            </Field>
            <Field label="Need visa sponsorship?" htmlFor="p-spons">
              <Select id="p-spons" value={d.needsSponsorship ?? ''} onChange={e => setField('needsSponsorship', e.target.value)}><option value="">Select</option><option value="yes">Yes</option><option value="no">No</option></Select>
            </Field>
            {text('workAuthDetails', 'Status details', { placeholder: 'e.g. U.S. citizen, F-1 with CPT' })}
            <Field label="Willing to relocate?" htmlFor="p-reloc">
              <Select id="p-reloc" value={d.willingToRelocate ?? ''} onChange={e => setField('willingToRelocate', e.target.value)}><option value="">Select</option><option value="yes">Yes</option><option value="no">No</option></Select>
            </Field>
            {text('availableFrom', 'Available from', { type: 'date' })}
            {text('availableUntil', 'Available until', { type: 'date' })}
          </div>
          <div className="mt-4"><Field label="Writing style for drafts (optional)" htmlFor="p-style" hint="e.g. Short sentences, no exclamation marks, mention I’m a first-gen student.">
            <Textarea id="p-style" rows={2} value={d.writingStyle ?? ''} onChange={e => setField('writingStyle', e.target.value)} maxLength={2000} />
          </Field></div>
        </Section>
      </div>

      <div className={cx('fixed inset-x-0 bottom-0 z-20 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur transition lg:left-64', dirty ? 'translate-y-0' : 'invisible translate-y-full')}>
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 sm:px-2">
          <span className="text-sm text-slate-600">{saveError ? <span className="text-red-600">{saveError}</span> : 'You have unsaved changes.'}</span>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => { setP(structuredClone(data!)); setDirty(false); setSaveError('') }}>Discard</Button>
            <Button icon={<Save className="h-4 w-4" />} loading={saving} onClick={save}>Save profile</Button>
          </div>
        </div>
      </div>
    </div>
  )
}

function ResumeCard({ profile, onChange, dirty }: { profile: Profile; onChange: (p: Profile) => void; dirty: boolean }) {
  const toast = useToast()
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [overwrite, setOverwrite] = useState(false)
  const [error, setError] = useState('')
  const r = profile.resume

  const upload = async (file: File) => {
    setError('')
    if (!/\.(pdf|docx|txt)$/i.test(file.name)) { setError('Upload a PDF, Word (.docx) or plain-text file.'); return }
    if (file.size > 5 * 1024 * 1024) { setError('The file is larger than 5 MB.'); return }
    if (dirty && !confirm('Uploading reloads your profile. Unsaved changes will be lost. Continue?')) return
    setBusy(true)
    const form = new FormData()
    form.append('file', file)
    try {
      const res = await api<{ profile: Profile; parsed_by: string; changed: string[]; warning: string | null }>(`/api/profile/resume?overwrite=${overwrite}`, { form })
      onChange(res.profile)
      if (res.warning) toast('error', res.warning)
      toast('success', res.changed.length ? `Resume read${res.parsed_by === 'ai' ? ' by Claude' : ''}. Updated: ${res.changed.join(', ')}.` : 'Resume uploaded. Your profile already had these details.')
    } catch (e) { setError((e as Error).message) } finally { setBusy(false); if (input.current) input.current.value = '' }
  }
  const remove = async () => {
    if (!confirm('Delete your stored resume? Your profile fields stay.')) return
    try { onChange(await api<Profile>('/api/profile/resume', { method: 'DELETE' })); toast('success', 'Resume deleted.') } catch (e) { toast('error', (e as Error).message) }
  }
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) upload(f) }

  return (
    <Section title="Resume" description="PDF, Word or text, up to 5 MB. We read it into your profile; nothing is shared publicly.">
      {error && <div className="mb-4"><ErrorBanner message={error} /></div>}
      {r.filename && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
          <FileText className="h-5 w-5 text-brand-600" />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium">{r.filename}</div>
            <div className="text-xs text-slate-500">Uploaded {timeAgo(r.uploaded_at)} · {r.chars.toLocaleString()} characters read {r.parsed_by && <Badge tone={r.parsed_by === 'ai' ? 'brand' : 'slate'} className="ml-1">{r.parsed_by === 'ai' ? 'Parsed by Claude' : 'Basic parsing'}</Badge>}</div>
          </div>
          <a href="/api/profile/resume" className="text-sm font-medium text-brand-600 hover:underline">Download</a>
          <Button variant="ghost" size="sm" icon={<Trash2 className="h-4 w-4" />} onClick={remove}>Delete</Button>
        </div>
      )}
      <div onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
        className={cx('flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition', drag ? 'border-brand-500 bg-brand-50' : 'border-slate-300')}>
        {busy ? <Spinner label="Reading your resume…" /> : <>
          <Upload className="h-8 w-8 text-slate-400" />
          <p className="mt-2 text-sm text-slate-700"><button type="button" onClick={() => input.current?.click()} className="font-semibold text-brand-600 hover:underline">{r.filename ? 'Upload a new version' : 'Choose a file'}</button> or drag it here</p>
          <label className="mt-3 flex items-center gap-2 text-xs text-slate-500">
            <input type="checkbox" checked={overwrite} onChange={e => setOverwrite(e.target.checked)} className="h-3.5 w-3.5 accent-brand-600" />
            Replace fields I’ve already filled in
          </label>
        </>}
        <input ref={input} type="file" accept=".pdf,.docx,.txt" className="hidden" onChange={e => e.target.files?.[0] && upload(e.target.files[0])} aria-label="Resume file" />
      </div>
    </Section>
  )
}
