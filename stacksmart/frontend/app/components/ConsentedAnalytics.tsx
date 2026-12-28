'use client'

import { Analytics, type BeforeSendEvent } from '@vercel/analytics/react'
import { readAnalyticsConsent, useAnalyticsConsent } from '@/lib/analytics-consent'

// Checked again for every event: once loaded, the script stays until the page is
// reloaded, so this is what stops it when someone changes their mind. Query
// strings are dropped because a sign-in return address can carry a code.
function beforeSend(event: BeforeSendEvent) {
  if (readAnalyticsConsent() !== 'accepted') return null
  return { ...event, url: event.url.split(/[?#]/)[0] }
}

/** The analytics script is not even downloaded until the visitor accepts. */
export default function ConsentedAnalytics() {
  return useAnalyticsConsent() === 'accepted' ? <Analytics beforeSend={beforeSend} /> : null
}
