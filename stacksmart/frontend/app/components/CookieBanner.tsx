'use client'

import Link from 'next/link'
import { setAnalyticsConsent, useAnalyticsConsent } from '@/lib/analytics-consent'

/**
 * Sticky, not fixed: it takes up its own space at the end of the page, so every
 * control above it can be scrolled clear. Menus and dialogs open over it.
 */
export default function CookieBanner() {
  if (useAnalyticsConsent() !== null) return null

  return (
    <section
      aria-label="Analytics choice"
      data-cookie-banner
      className="sticky bottom-0 z-30 animate-fade-in-up border-t border-border-subtle bg-surface motion-reduce:animate-none"
    >
      <div className="mx-auto flex w-full max-w-4xl items-center justify-between gap-3 px-4 py-2 sm:px-6 sm:py-4">
        <p className="text-xs leading-snug text-text-secondary sm:text-sm">
          Allow page-visit analytics?{' '}
          <Link href="/privacy" className="whitespace-nowrap underline hover:text-text-primary">
            Privacy Policy
          </Link>
        </p>
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => setAnalyticsConsent('declined')}
            className="min-h-11 rounded-lg border border-border px-3 text-sm font-medium text-text-secondary transition-colors hover:text-text-primary sm:px-5"
          >
            Decline
          </button>
          <button type="button" onClick={() => setAnalyticsConsent('accepted')} className="btn-gradient min-h-11 px-3 text-sm font-semibold sm:px-5">
            Accept
          </button>
        </div>
      </div>
    </section>
  )
}
