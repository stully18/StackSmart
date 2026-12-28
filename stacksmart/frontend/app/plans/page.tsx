'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { FileText, Trash2 } from 'lucide-react'
import { useAuth } from '@/app/context/AuthContext'
import { Modal } from '@/app/components/Modal'
import { SkeletonCard } from '@/app/components/Skeletons'
import PageLoading from '@/components/PageLoading'
import { ApiError, deletePlan, fetchPlans } from '@/lib/api'
import { RISK_LABELS, usd } from '@/lib/format'
import type { SavedPlan } from '@/types'

const SAVINGS = 'HYSA'

const planDate = (plan: SavedPlan) =>
  new Date(plan.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })

export default function MyPlansPage() {
  const router = useRouter()
  const { user, isLoading: authLoading } = useAuth()
  const userId = user?.id
  const [plans, setPlans] = useState<SavedPlan[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [toDelete, setToDelete] = useState<SavedPlan | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  useEffect(() => {
    if (!authLoading && !user) router.push('/auth/login')
  }, [authLoading, user, router])

  const load = useCallback(async () => {
    setError(null)
    try {
      setPlans(await fetchPlans())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load your plans.')
    }
  }, [])

  useEffect(() => {
    if (userId) void load()
  }, [userId, load])

  const confirmDelete = async () => {
    if (!toDelete) return
    setDeleting(true)
    setDeleteError(null)
    try {
      await deletePlan(toDelete.plan_id)
    } catch (err) {
      // Already deleted, perhaps in another tab, is the result the user wanted.
      if (!(err instanceof ApiError && err.status === 404)) {
        setDeleteError(err instanceof Error ? err.message : 'This plan was not deleted. Please try again.')
        setDeleting(false)
        return
      }
    }
    setPlans((current) => current?.filter((plan) => plan.plan_id !== toDelete.plan_id) ?? null)
    setToDelete(null)
    setDeleting(false)
  }

  if (authLoading || !user) return <PageLoading />

  return (
    <main className="min-h-screen bg-background px-4 py-8 sm:px-6 sm:py-12">
      <div className="mx-auto max-w-3xl">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-3xl font-semibold tracking-tight text-text-primary sm:text-4xl">My plans</h1>
            <p className="mt-2 text-text-secondary">Every investment plan you generate is saved here.</p>
          </div>
          {plans && plans.length > 0 && (
            <Link href="/tools/investment-plan" className="btn-gradient inline-flex min-h-11 items-center rounded-lg px-5 py-2 text-sm">New plan</Link>
          )}
        </div>

        {error && (
          <div role="alert" className="mt-8 rounded-lg border-l-4 border-destructive bg-surface p-4 text-sm text-red-400">
            {error} <button type="button" onClick={() => void load()} className="font-semibold underline">Try again</button>
          </div>
        )}

        {!plans && !error && (
          <div role="status" aria-label="Loading your plans" className="mt-8 space-y-4"><SkeletonCard count={3} /></div>
        )}

        {plans?.length === 0 && (
          <div className="mt-8 rounded-xl border border-border-subtle bg-surface p-8 text-center sm:p-12">
            <FileText size={40} className="mx-auto text-text-muted" aria-hidden />
            <h2 className="mt-4 text-xl font-semibold text-text-primary">No plans yet</h2>
            <p className="mx-auto mt-2 max-w-sm text-sm text-text-secondary">Choose a monthly amount and a risk level, and your first plan will show up here.</p>
            <Link href="/tools/investment-plan" className="btn-gradient mt-6 inline-flex min-h-11 items-center rounded-lg px-6 py-2">Create a plan</Link>
          </div>
        )}

        {plans && plans.length > 0 && (
          <ul className="mt-8 space-y-4">
            {plans.map((plan, index) => (
              <li key={plan.plan_id}>
                <PlanCard plan={plan} open={index === 0} onDelete={() => { setDeleteError(null); setToDelete(plan) }} />
              </li>
            ))}
          </ul>
        )}
        <p className="mt-8 text-xs leading-relaxed text-text-secondary">Educational examples, not financial advice. Prices are from the day each plan was made.</p>
      </div>

      <Modal
        isOpen={toDelete !== null}
        title="Delete this plan?"
        description={toDelete ? `Your ${usd(toDelete.monthly_amount)} a month plan from ${planDate(toDelete)} will be removed for good.` : undefined}
        confirmText="Delete plan"
        loadingText="Deleting..."
        isDangerous
        isLoading={deleting}
        onConfirm={() => void confirmDelete()}
        onCancel={() => setToDelete(null)}
      >
        {deleteError && <p role="alert" className="text-sm text-red-400">{deleteError}</p>}
      </Modal>
    </main>
  )
}

function PlanCard({ plan, open, onDelete }: { plan: SavedPlan; open: boolean; onDelete: () => void }) {
  // A low-risk plan is a savings account, which has no ticker or price to show.
  const savings = plan.allocations.find((item) => item.ticker === SAVINGS)
  const fundsOnly = plan.allocations.filter((item) => item.ticker !== SAVINGS)

  return (
    <article className="rounded-xl border border-border-subtle bg-surface p-5 sm:p-6">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm text-text-secondary"><time dateTime={plan.created_at}>{planDate(plan)}</time></p>
          <h2 className="mt-1 text-xl font-semibold text-text-primary">{usd(plan.monthly_amount)} a month</h2>
          <p className="mt-1 text-sm text-text-secondary">
            {RISK_LABELS[plan.risk_level] ?? plan.risk_level} · {plan.ai_model ? 'Personalized with AI' : 'Rule-based'}
          </p>
        </div>
        <button type="button" onClick={onDelete} aria-label={`Delete plan from ${planDate(plan)}`}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-text-secondary hover:bg-destructive/10 hover:text-red-400">
          <Trash2 size={18} aria-hidden />
        </button>
      </div>
      {plan.goal_text && <p className="mt-3 break-words text-sm text-text-primary"><span className="text-text-secondary">Goal: </span>{plan.goal_text}</p>}

      {fundsOnly.length === 0 ? (
        <div className="mt-4 border-t border-border-subtle pt-4 text-sm">
          <p className="flex justify-between gap-4 font-semibold text-text-primary">
            <span>{savings?.name ?? 'High-yield savings'}</span>
            <span>{usd(savings?.monthly_amount ?? plan.monthly_amount)}</span>
          </p>
          {savings?.reason && <p className="mt-2 text-text-secondary">{savings.reason}</p>}
        </div>
      ) : (
        <details open={open} className="mt-4 border-t border-border-subtle pt-4">
          <summary className="cursor-pointer text-sm font-medium text-primary">
            {fundsOnly.length} {fundsOnly.length === 1 ? 'fund' : 'funds'}: {fundsOnly.map((item) => item.ticker).join(', ')}
          </summary>
          <ul className="mt-2 divide-y divide-border-subtle">
            {fundsOnly.map((item) => (
              <li key={item.ticker} className="py-4 last:pb-0">
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0">
                    <p className="font-semibold text-text-primary">{item.ticker}</p>
                    <p className="text-sm text-text-secondary">{item.name}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="font-semibold text-text-primary">{usd(item.monthly_amount)}</p>
                    <p className="text-sm text-text-secondary">{item.percentage}%</p>
                  </div>
                </div>
                {item.reason && <p className="mt-2 text-sm text-text-secondary">{item.reason}</p>}
                <p className="mt-2 text-xs text-text-secondary">
                  Price that day: {item.price_at_recommendation === null ? 'not available' : usd(item.price_at_recommendation)}
                </p>
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  )
}
