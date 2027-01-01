export type User = { id: number; email: string; name: string; created_at: string; ai_enabled: boolean }

export type RoleKind = 'software' | 'data' | 'hardware' | 'product' | 'quant'

export type Internship = {
  id: number; company: string; title: string; url: string; locations: string[]; is_remote: boolean; category: string
  role_kinds: string[]; terms: string[]; degrees: string[]; sponsorship: string; sources: string[]
  date_posted: string | null; active: boolean; first_seen: string | null; has_description: boolean; analyzed: boolean
  score?: number; reasons?: string[]; concerns?: string[]; hidden?: boolean; ai_score?: number | null
  application?: { id: number; status: AppStatus } | null
}

export type PostingAnalysis = {
  summary: string; responsibilities: string[]; required_skills: string[]; preferred_skills: string[]
  qualifications: string[]; eligibility_notes: string[]; pay: string; work_mode: string; tips: string[]
}

export type AiMatch = {
  score: number; verdict: 'strong' | 'good' | 'fair' | 'weak'; summary: string; strengths: string[]; gaps: string[]
  eligibility_risks: string[]; advice: string[]; talking_points: string[]; created_at: string; stale: boolean
}

export type InternshipDetail = Internship & {
  description: string; fetch_error: string; fetched_at: string | null
  details: { site?: string; location?: string; deadline?: string; pay?: string; posted?: string; apply_url?: string
    questions?: { label: string; required: boolean; kind: string; options: string[] }[] }
  analysis: PostingAnalysis | null; ai_match: AiMatch | null; questions: string[]
  eligibility: { verdict: 'ok' | 'check' | 'skip'; reasons: string[] } | null
}

export type Page<T> = { items: T[]; total: number; page: number; page_size: number; pages: number }

export const STATUSES = ['saved', 'preparing', 'ready', 'applied', 'interviewing', 'offer', 'rejected', 'withdrawn'] as const
export type AppStatus = typeof STATUSES[number]

export type Application = {
  id: number; internship_id: number | null; company: string; title: string; url: string; location: string
  status: AppStatus; notes: string; follow_up_date: string | null; applied_at: string | null
  draft_state: 'none' | 'draft' | 'approved'; approved_at: string | null; created_at: string; updated_at: string
}

export type ApplicationDetail = Application & {
  cover_letter: string; answers: { question: string; answer: string }[]
  events: { kind: string; message: string; created_at: string }[]
  posting_questions: string[]; notes_for_candidate?: string[]
  internship?: { id: number; active: boolean; apply_url: string; has_description: boolean }
}

export type Profile = {
  data: Record<string, any>; skills: string[]; interests: string[]; role_types: RoleKind[]
  preferred_locations: string[]; remote_preference: 'any' | 'remote' | 'hybrid' | 'onsite'; target_term: string
  resume: { filename: string; uploaded_at: string | null; parsed_by: string; has_text: boolean; chars: number }
  completeness: { percent: number; missing: string[] }; updated_at: string | null
}

export type Notification = { id: number; kind: string; title: string; body: string; link: string; read: boolean; created_at: string }

export type DiscoveryRun = { id: number; status: string; started_at: string; finished_at: string | null; added: number
  updated: number; deactivated: number; duplicates: number; errors: { source: string; error: string }[] }

export type Dashboard = {
  name: string; profile: { percent: number; missing: string[] }
  applications: { by_status: Partial<Record<AppStatus, number>>; total: number; awaiting_review: number; ready: number }
  top_matches: Internship[]; new_this_week: number; strong_matches: number; active_internships: number
  follow_ups: { id: number; company: string; title: string; follow_up_date: string }[]
  discovery: DiscoveryRun | null; unread_notifications: number
}

export type Settings = { name: string; email: string; notify_in_app: boolean; notify_email: boolean; notify_min_score: number
  email_available: boolean; ai_enabled: boolean; ai_model: string | null }
