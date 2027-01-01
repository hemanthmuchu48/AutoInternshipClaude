import { Link } from 'react-router-dom'
import { ArrowRight, Bell, Briefcase, CalendarClock, CheckCircle2, Compass, RefreshCw, Sparkles, UserRound } from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { Badge, Card, EmptyState, ErrorBanner, ScoreBadge, Spinner, STATUS_STYLE, timeAgo } from '../components/ui'
import { useApi } from '../hooks'
import { STATUSES, type Dashboard } from '../types'

function Stat({ icon: Icon, label, value, to, tone = 'brand' }: { icon: typeof Bell; label: string; value: number | string; to: string; tone?: string }) {
  const tones: Record<string, string> = { brand: 'bg-brand-50 text-brand-600', green: 'bg-emerald-50 text-emerald-600', amber: 'bg-amber-50 text-amber-600', blue: 'bg-sky-50 text-sky-600' }
  return (
    <Link to={to} className="group rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-brand-200 hover:shadow">
      <div className={`mb-3 inline-flex rounded-lg p-2 ${tones[tone]}`}><Icon className="h-4 w-4" /></div>
      <div className="text-2xl font-bold text-slate-900">{value}</div>
      <div className="text-sm text-slate-500 group-hover:text-slate-700">{label}</div>
    </Link>
  )
}

export default function DashboardPage() {
  const { data, error, loading, reload } = useApi<Dashboard>('/api/dashboard')
  if (loading && !data) return <Spinner label="Loading your dashboard…" />
  if (error) return <ErrorBanner message={error} onRetry={() => reload()} />
  if (!data) return null
  const apps = data.applications
  const pipeline = STATUSES.filter(s => !['rejected', 'withdrawn'].includes(s))

  return (
    <div className="space-y-6">
      <PageHeader title={`Welcome${data.name ? `, ${data.name.split(' ')[0]}` : ''}`} subtitle="Here’s where your internship search stands." />

      {data.profile.percent < 100 && (
        <Card className="flex flex-col gap-4 border-brand-200 bg-brand-50/50 p-5 sm:flex-row sm:items-center">
          <div className="flex-1">
            <div className="flex items-center gap-2 font-semibold text-slate-900"><UserRound className="h-4 w-4 text-brand-600" />Your profile is {data.profile.percent}% complete</div>
            <p className="mt-1 text-sm text-slate-600">Better matches need: {data.profile.missing.join(', ')}.</p>
            <div className="mt-3 h-2 w-full max-w-md overflow-hidden rounded-full bg-white"><div className="h-full rounded-full bg-brand-600" style={{ width: `${data.profile.percent}%` }} /></div>
          </div>
          <Link to="/profile" className="inline-flex items-center gap-1 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">Complete profile <ArrowRight className="h-4 w-4" /></Link>
        </Card>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat icon={Sparkles} label="Strong matches (70+)" value={data.strong_matches} to="/discover?sort=match&min_score=70" />
        <Stat icon={Compass} label="New this week" value={data.new_this_week} to="/discover?sort=newest&posted_within=7" tone="blue" />
        <Stat icon={Briefcase} label="Applications" value={apps.total} to="/applications" tone="green" />
        <Stat icon={CheckCircle2} label="Drafts to review" value={apps.awaiting_review} to="/applications?status=preparing" tone="amber" />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
            <h2 className="font-semibold">Top matches for you</h2>
            <Link to="/discover" className="text-sm font-medium text-brand-600 hover:underline">See all</Link>
          </div>
          {data.top_matches.length === 0 ? (
            <EmptyState icon={<Compass className="h-5 w-5" />} title="No internships yet"
              body={data.active_internships === 0 ? 'The internship lists haven’t been loaded yet. Open Discover and refresh them.' : 'Add skills and role types to your profile to see matches.'}
              action={<Link to={data.active_internships === 0 ? '/discover' : '/profile'} className="text-sm font-medium text-brand-600">{data.active_internships === 0 ? 'Open Discover' : 'Edit profile'}</Link>} />
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.top_matches.map(m => (
                <li key={m.id}>
                  <Link to={`/internships/${m.id}`} className="flex items-center gap-4 px-5 py-3 hover:bg-slate-50">
                    <ScoreBadge score={m.score ?? 0} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium text-slate-900">{m.title}</div>
                      <div className="truncate text-sm text-slate-500">{m.company} · {m.is_remote ? 'Remote' : m.locations.slice(0, 2).join(', ') || 'Location not listed'}</div>
                    </div>
                    <ArrowRight className="h-4 w-4 shrink-0 text-slate-400" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="space-y-6">
          <Card className="p-5">
            <h2 className="mb-3 font-semibold">Application pipeline</h2>
            {apps.total === 0 ? <p className="text-sm text-slate-500">Save an internship from Discover to start tracking.</p> : (
              <ul className="space-y-2">
                {pipeline.map(s => (
                  <li key={s}>
                    <Link to={`/applications?status=${s}`} className="flex items-center justify-between rounded-md px-1 py-0.5 text-sm hover:bg-slate-50">
                      <Badge tone={STATUS_STYLE[s].tone}>{STATUS_STYLE[s].label}</Badge>
                      <span className="font-semibold text-slate-700">{apps.by_status[s] ?? 0}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 flex items-center gap-2 font-semibold"><CalendarClock className="h-4 w-4 text-slate-500" />Follow-ups due</h2>
            {data.follow_ups.length === 0 ? <p className="text-sm text-slate-500">Nothing due in the next 3 days.</p> : (
              <ul className="space-y-2 text-sm">
                {data.follow_ups.map(f => (
                  <li key={f.id}><Link to={`/applications/${f.id}`} className="block rounded-md p-1 hover:bg-slate-50">
                    <div className="font-medium">{f.company}</div>
                    <div className="text-slate-500">{f.title} · {new Date(f.follow_up_date + 'T00:00').toLocaleDateString()}</div>
                  </Link></li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="p-5 text-sm">
            <h2 className="mb-2 flex items-center gap-2 font-semibold"><RefreshCw className="h-4 w-4 text-slate-500" />Internship lists</h2>
            <p className="text-slate-600">{data.active_internships.toLocaleString()} open internships.</p>
            {data.discovery && <p className="mt-1 text-slate-500">Last refreshed {timeAgo(data.discovery.finished_at ?? data.discovery.started_at)} ({data.discovery.status}).</p>}
          </Card>
        </div>
      </div>
    </div>
  )
}
