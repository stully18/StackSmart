'use client'

import { useEffect, useRef, useState } from 'react'
import NumberInput from '@/components/ui/NumberInput'
import { inputClass, SubmitButton } from '@/components/auth/AuthUI'
import { useFinancialData } from '@/app/context/FinancialContext'
import { GOAL_LABELS, RISK_LABELS } from '@/lib/format'
import type { FinancialProfile, GoalCode, RiskLevel } from '@/types'
import { SettingsCard, type Message } from './SettingsCard'

const EMPTY = { budget: '', savings: '', emergency: '', risk: '', goal: '', years: '' }

const toForm = (profile: FinancialProfile): typeof EMPTY => ({
  budget: profile.monthly_budget?.toString() ?? '',
  savings: profile.current_savings?.toString() ?? '',
  emergency: profile.has_emergency_fund == null ? '' : profile.has_emergency_fund ? 'yes' : 'no',
  risk: profile.risk_level ?? '',
  goal: profile.goal_code ?? '',
  years: profile.time_horizon_years?.toString() ?? '',
})

// Blank means unanswered, which is saved as null rather than as 0 or "no".
const toNumber = (value: string) => (value === '' ? null : Number(value))
const labelClass = 'block text-sm font-medium text-text-secondary mb-2'

export default function FinancialProfileCard() {
  const { profile, isLoading, loadError, reload, saveProfile } = useFinancialData()
  const [form, setForm] = useState(EMPTY)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<Message>(null)
  const edited = useRef(false)

  useEffect(() => {
    if (profile && !edited.current) setForm(toForm(profile))
  }, [profile])

  const change = (field: keyof typeof EMPTY) => (event: { target: { value: string } }) => {
    edited.current = true
    setMessage(null)
    setForm((current) => ({ ...current, [field]: event.target.value }))
  }

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setSaving(true)
    setMessage(null)
    try {
      const saved = await saveProfile({
        monthly_budget: toNumber(form.budget),
        current_savings: toNumber(form.savings),
        has_emergency_fund: form.emergency === '' ? null : form.emergency === 'yes',
        risk_level: (form.risk || null) as RiskLevel | null,
        goal_code: (form.goal || null) as GoalCode | null,
        time_horizon_years: toNumber(form.years),
      })
      edited.current = false
      setForm(toForm(saved))
      setMessage({ type: 'success', text: 'Financial profile saved' })
    } catch (error) {
      setMessage({ type: 'error', text: error instanceof Error ? error.message : 'Your profile was not saved. Please try again.' })
    } finally {
      setSaving(false)
    }
  }

  return (
    <SettingsCard title="Financial profile" description="Optional. Leave blank anything you would rather not answer." message={message}>
      {loadError && !profile ? (
        <p role="alert" className="text-sm text-red-400">
          {loadError} <button type="button" onClick={() => void reload()} className="font-semibold underline">Try again</button>
        </p>
      ) : !profile ? (
        <p role="status" className="text-sm text-text-secondary">{isLoading ? 'Loading your profile...' : 'Loading...'}</p>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="profile-budget" className={labelClass}>Monthly spare cash ($)</label>
              <NumberInput id="profile-budget" stepperLabel="Monthly spare cash" min="0" max="1000000000" step="0.01"
                value={form.budget} onChange={change('budget')} disabled={saving} className={inputClass} />
            </div>
            <div>
              <label htmlFor="profile-savings" className={labelClass}>Current savings ($)</label>
              <NumberInput id="profile-savings" stepperLabel="Current savings" min="0" max="1000000000000" step="0.01"
                value={form.savings} onChange={change('savings')} disabled={saving} className={inputClass} />
            </div>
            <div>
              <label htmlFor="profile-emergency" className={labelClass}>3 to 6 months of expenses saved?</label>
              <select id="profile-emergency" value={form.emergency} onChange={change('emergency')} disabled={saving} className={inputClass}>
                <option value="">Not answered</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </div>
            <div>
              <label htmlFor="profile-risk" className={labelClass}>Risk level</label>
              <select id="profile-risk" value={form.risk} onChange={change('risk')} disabled={saving} className={inputClass}>
                <option value="">Not answered</option>
                {Object.entries(RISK_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="profile-goal" className={labelClass}>Main goal</label>
              <select id="profile-goal" value={form.goal} onChange={change('goal')} disabled={saving} className={inputClass}>
                <option value="">Not answered</option>
                {Object.entries(GOAL_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
            </div>
            <div>
              <label htmlFor="profile-years" className={labelClass}>Time horizon (years)</label>
              <NumberInput id="profile-years" stepperLabel="Time horizon" min="1" max="50" step="1"
                value={form.years} onChange={change('years')} disabled={saving} className={inputClass} />
            </div>
          </div>
          <SubmitButton busy={saving} busyText="Saving...">Save profile</SubmitButton>
        </form>
      )}
    </SettingsCard>
  )
}
