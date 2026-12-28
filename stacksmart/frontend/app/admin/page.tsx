'use client'

import { useCallback, useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { useAuth } from '@/app/context/AuthContext'
import PageLoading from '@/components/PageLoading'
import { ApiError, fetchAdminStats } from '@/lib/api'
import type { AdminStats } from '@/types'
import { BarList, SignupChart } from './charts'

const REACTIONS: Record<string, string> = {
  useful: 'Useful result',
  confusing: 'Confusing result',
  'missing-context': 'Missing context',
  bug: 'Something broke',
}

const sentence = (code: string) => {
  const words = code.replace(/_/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export default function AdminPage() {
  const router = useRouter()
  const { user, account, accountError, isLoading: authLoading, reloadAccount } = useAuth()
  const [stats, setStats] = useState<AdminStats | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refused, setRefused] = useState(false)
  const isAdmin = account?.is_admin === true

  useEffect(() => {
    if (!authLoading && !user) router.push('/auth/login')
  }, [authLoading, user, router])

  // The API checks the role itself on every request; this page only follows its answer.
  const load = useCallback(async () => {
    setError(null)
    try {
      setStats(await fetchAdminStats())
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setStats(null)
        setRefused(true)
      } else {
        setError(err instanceof Error ? err.message : 'Unable to load the totals.')
      }
    }
  }, [])

  useEffect(() => {
    if (isAdmin) void load()
  }, [isAdmin, load])

  if (authLoading || !user) return <PageLoading />

  if (!account) {
    if (!accountError) return <PageLoading />
    return (
      <Centered title="Unable to load this page">
        {accountError} <button type="button" onClick={() => void reloadAccount()} className="font-semibold text-primary underline">Try again</button>
      </Centered>
    )
  }
  if (!isAdmin || refused) return <Centered title="Page not available">Your account does not have access to this page.</Centered>

  const tiles = stats && [
    ['Total users', stats.total_users],
    ['Active, last 7 days', stats.active_users_7d],
    ['Active, last 30 days', stats.active_users_30d],
    ['Returning users', stats.returning_users],
    ['Loans saved', stats.loans_saved],
    ['Plans generated', stats.plans_generated],
  ] as const

  return (
    <main className="min-h-screen bg-background px-4 py-8 sm:px-6 sm:py-12">
      <div className="mx-auto max-w-6xl">
        <h1 className="text-3xl font-semibold tracking-tight text-text-primary sm:text-4xl">Admin</h1>
        <p className="mt-2 text-text-secondary">Site totals only. Nobody&apos;s personal numbers are shown here.</p>

        {error && (
          <div role="alert" className="mt-8 rounded-lg border-l-4 border-destructive bg-surface p-4 text-sm text-red-400">
            {error} <button type="button" onClick={() => void load()} className="font-semibold underline">Try again</button>
          </div>
        )}
        {!stats && !error && <p role="status" className="mt-8 text-text-secondary">Loading totals...</p>}

        {stats && tiles && (
          <div className="mt-8 space-y-6">
            <dl className="grid grid-cols-2 gap-4 lg:grid-cols-6">
              {tiles.map(([label, value]) => (
                <div key={label} className="rounded-xl border border-border-subtle bg-surface p-5">
                  <dt className="text-sm text-text-secondary">{label}</dt>
                  <dd className="mt-2 text-3xl font-semibold tracking-tight text-text-primary">{value.toLocaleString('en-US')}</dd>
                </div>
              ))}
            </dl>
            <Panel><SignupChart days={stats.signups_by_day} /></Panel>
            <div className="grid gap-6 lg:grid-cols-3">
              <Panel>
                <BarList title="Most recommended funds" note="Plans that include each fund" empty="No plans yet."
                  items={stats.top_funds.map((fund) => ({ key: fund.ticker, label: fund.ticker, detail: fund.name, count: fund.plan_count }))} />
              </Panel>
              <Panel>
                <BarList title="Feedback" note="Reactions sent" empty="No feedback yet."
                  items={stats.feedback_by_reaction.map((item) => ({ key: item.reaction, label: REACTIONS[item.reaction] ?? sentence(item.reaction), count: item.count }))} />
              </Panel>
              <Panel>
                <BarList title="Activity" note="Events recorded" empty="No activity yet."
                  items={stats.events_by_type.map((item) => ({ key: item.event_type, label: sentence(item.event_type), count: item.count }))} />
              </Panel>
            </div>
          </div>
        )}
      </div>
    </main>
  )
}

function Panel({ children }: { children: React.ReactNode }) {
  return <section className="min-w-0 rounded-xl border border-border-subtle bg-surface p-5 sm:p-6">{children}</section>
}

function Centered({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="flex min-h-[70vh] items-center justify-center bg-background p-6 text-center">
      <div>
        <h1 className="text-2xl font-semibold text-text-primary">{title}</h1>
        <p className="mt-2 text-text-secondary">{children}</p>
      </div>
    </main>
  )
}
