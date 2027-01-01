import { useNavigate } from 'react-router-dom'
import { Bell, CalendarClock, CheckCheck, Sparkles, X } from 'lucide-react'
import { api } from '../api'
import { PageHeader } from '../components/Layout'
import { Button, Card, cx, EmptyState, ErrorBanner, Spinner, timeAgo, useToast } from '../components/ui'
import { useApi } from '../hooks'
import type { Notification } from '../types'

export default function NotificationsPage() {
  const nav = useNavigate()
  const toast = useToast()
  const { data, error, loading, reload, setData } = useApi<{ items: Notification[]; unread: number }>('/api/notifications?limit=100')
  const changed = () => window.dispatchEvent(new Event('notifications:changed'))

  const open = async (n: Notification) => {
    if (!n.read) { await api(`/api/notifications/${n.id}/read`, { method: 'POST' }).catch(() => {}); changed() }
    if (n.link) nav(n.link)
    else setData(d => d && { unread: Math.max(0, d.unread - (n.read ? 0 : 1)), items: d.items.map(x => x.id === n.id ? { ...x, read: true } : x) })
  }
  const readAll = async () => {
    try { await api('/api/notifications/read-all', { method: 'POST' }); setData(d => d && { unread: 0, items: d.items.map(x => ({ ...x, read: true })) }); changed() }
    catch (e) { toast('error', (e as Error).message) }
  }
  const remove = async (n: Notification) => {
    try { await api(`/api/notifications/${n.id}`, { method: 'DELETE' }); setData(d => d && { unread: d.unread - (n.read ? 0 : 1), items: d.items.filter(x => x.id !== n.id) }); changed() }
    catch (e) { toast('error', (e as Error).message) }
  }

  return (
    <div>
      <PageHeader title="Notifications" subtitle="New strong matches and follow-up reminders."
        actions={data?.unread ? <Button variant="secondary" icon={<CheckCheck className="h-4 w-4" />} onClick={readAll}>Mark all read</Button> : undefined} />
      {error ? <ErrorBanner message={error} onRetry={() => reload()} /> : loading && !data ? <Spinner /> : !data?.items.length ? (
        <Card><EmptyState icon={<Bell className="h-5 w-5" />} title="You’re all caught up" body="We’ll let you know when new internships match your profile, or a follow-up is due. Adjust alerts in Settings." /></Card>
      ) : (
        <Card className="divide-y divide-slate-100">
          {data.items.map(n => (
            <div key={n.id} className={cx('flex items-start gap-3 p-4', !n.read && 'bg-brand-50/40')}>
              <div className={cx('mt-0.5 rounded-full p-2', n.kind === 'follow_up' ? 'bg-amber-50 text-amber-600' : 'bg-brand-50 text-brand-600')}>
                {n.kind === 'follow_up' ? <CalendarClock className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
              </div>
              <button onClick={() => open(n)} className="min-w-0 flex-1 text-left">
                <div className={cx('text-sm', n.read ? 'text-slate-700' : 'font-semibold text-slate-900')}>{n.title}</div>
                {n.body && <div className="mt-0.5 text-sm text-slate-500">{n.body}</div>}
                <div className="mt-1 text-xs text-slate-400">{timeAgo(n.created_at)}</div>
              </button>
              <button onClick={() => remove(n)} className="rounded p-1 text-slate-400 hover:bg-slate-100" aria-label="Delete notification"><X className="h-4 w-4" /></button>
            </div>
          ))}
        </Card>
      )}
    </div>
  )
}
