import { Link } from 'react-router-dom'
import { ArrowRight, BellRing, Brain, CheckCircle2, Compass, FileText, ListChecks, ShieldCheck, Sparkles } from 'lucide-react'
import { useAuth } from '../auth'
import { Logo } from '../components/Layout'

const FEATURES = [
  { icon: Compass, title: 'Discovery, refreshed daily', body: 'Thousands of internships from the SimplifyJobs, speedyapply and vanshb03 lists, deduplicated across sources.' },
  { icon: Brain, title: 'Matching that explains itself', body: 'Every posting is scored against your skills, role types, locations and term, with the reasons shown. Claude adds a deeper fit review on demand.' },
  { icon: FileText, title: 'Resume to profile in seconds', body: 'Upload a PDF or Word resume. Claude reads it into your profile: education, experience, projects and skills.' },
  { icon: Sparkles, title: 'Tailored application drafts', body: "Cover letters and answers to the form's own questions, written only from facts in your profile." },
  { icon: ListChecks, title: 'One tracker for everything', body: 'Saved, preparing, ready, applied, interviewing, offer. Follow-up reminders and CSV export included.' },
  { icon: BellRing, title: 'Alerts for strong matches', body: 'Get notified when a new posting clears the match score you choose.' },
]

export default function Landing() {
  const { user } = useAuth()
  return (
    <div className="min-h-screen bg-white">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4 sm:px-6">
        <Logo />
        <nav className="flex items-center gap-2">
          {user ? (
            <Link to="/dashboard" className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">Open dashboard</Link>
          ) : (<>
            <Link to="/login" className="rounded-lg px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">Sign in</Link>
            <Link to="/register" className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">Get started</Link>
          </>)}
        </nav>
      </header>

      <section className="relative overflow-hidden">
        <div className="absolute inset-0 -z-10 bg-gradient-to-b from-brand-50 via-white to-white" />
        <div className="mx-auto max-w-6xl px-4 pb-16 pt-14 text-center sm:px-6 sm:pt-20">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1 text-xs font-medium text-brand-700 ring-1 ring-brand-200">
            <Sparkles className="h-3.5 w-3.5" /> AI internship assistant, powered by Claude
          </span>
          <h1 className="mx-auto mt-6 max-w-3xl text-4xl font-bold tracking-tight text-slate-900 sm:text-5xl">
            Find the internships that fit you, and apply with confidence.
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-lg text-slate-600">
            AutoInternship finds openings, explains how well each one matches your profile, drafts tailored applications for your review,
            and tracks every application from one dashboard.
          </p>
          <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
            <Link to={user ? '/dashboard' : '/register'} className="inline-flex items-center justify-center gap-2 rounded-lg bg-brand-600 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-brand-700">
              {user ? 'Go to your dashboard' : 'Create a free account'} <ArrowRight className="h-4 w-4" />
            </Link>
            {!user && <Link to="/login" className="inline-flex items-center justify-center rounded-lg border border-slate-300 px-5 py-3 text-sm font-semibold text-slate-700 hover:bg-slate-50">Sign in</Link>}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 pb-16 sm:px-6">
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, body }) => (
            <div key={title} className="rounded-xl border border-slate-200 p-6">
              <div className="mb-4 inline-flex rounded-lg bg-brand-50 p-2.5 text-brand-600"><Icon className="h-5 w-5" /></div>
              <h3 className="font-semibold text-slate-900">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{body}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="border-y border-slate-200 bg-slate-50">
        <div className="mx-auto grid max-w-6xl grid-cols-1 gap-8 px-4 py-14 sm:px-6 lg:grid-cols-2">
          <div>
            <div className="mb-3 inline-flex rounded-lg bg-emerald-50 p-2.5 text-emerald-600"><ShieldCheck className="h-5 w-5" /></div>
            <h2 className="text-2xl font-bold tracking-tight text-slate-900">You stay in control</h2>
            <p className="mt-3 text-slate-600">AI drafts, you decide. Nothing is ever submitted to an employer for you.</p>
          </div>
          <ul className="space-y-3 text-sm text-slate-700">
            {['Every AI draft is reviewed and approved by you before it can be used.',
              'Applications are submitted by you, on the employer’s own site.',
              'Only public internship lists and public job-posting data are read. No LinkedIn, no scraping behind logins, no CAPTCHA tricks.',
              'Drafts use only facts from your profile and flag anything you need to fill in.',
              'Your data stays yours: export it any time, delete your account in one step.'].map(t => (
              <li key={t} className="flex gap-2"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />{t}</li>
            ))}
          </ul>
        </div>
      </section>

      <footer className="mx-auto max-w-6xl px-4 py-8 text-center text-xs text-slate-500 sm:px-6">
        AutoInternship is open source (MIT). Not affiliated with or endorsed by Anthropic or any employer.
      </footer>
    </div>
  )
}
