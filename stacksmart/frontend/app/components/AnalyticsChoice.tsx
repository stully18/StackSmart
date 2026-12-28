'use client'

import { setAnalyticsConsent, useAnalyticsConsent } from '@/lib/analytics-consent'

/** Lets a visitor see and change their answer to the analytics banner. */
export default function AnalyticsChoice() {
  const consent = useAnalyticsConsent()
  const isOn = consent === 'accepted'
  return (
    <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-subtle bg-surface p-4 text-sm">
      <p role="status" className="text-text-primary">Analytics are {isOn ? 'on' : 'off'} in this browser.</p>
      <button
        type="button"
        onClick={() => setAnalyticsConsent(isOn ? 'declined' : 'accepted')}
        className="min-h-11 rounded-lg border border-border px-4 font-medium text-text-secondary transition-colors hover:text-text-primary"
      >
        Turn {isOn ? 'off' : 'on'}
      </button>
    </div>
  )
}
