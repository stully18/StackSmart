import { useSyncExternalStore } from 'react';

const KEY = 'stacksmart-cookie-consent';

/** `null` until the visitor answers. Analytics may only run on `accepted`. */
export type AnalyticsConsent = 'accepted' | 'declined' | null;

const listeners = new Set<() => void>();
// Used when the browser blocks storage, so the answer still holds for this page.
let unsaved: AnalyticsConsent = null;

export function readAnalyticsConsent(): AnalyticsConsent {
  try {
    const stored = localStorage.getItem(KEY);
    if (stored === 'true') return 'accepted';
    return stored === null ? unsaved : 'declined';
  } catch {
    return unsaved;
  }
}

export function setAnalyticsConsent(consent: 'accepted' | 'declined') {
  unsaved = consent;
  try {
    localStorage.setItem(KEY, consent === 'accepted' ? 'true' : 'false');
  } catch {
    // Not remembered next time; the visitor is asked again.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener('storage', listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener('storage', listener);
  };
}

/** The current answer, or `undefined` while the page is still server-rendered. */
export function useAnalyticsConsent(): AnalyticsConsent | undefined {
  return useSyncExternalStore<AnalyticsConsent | undefined>(subscribe, readAnalyticsConsent, () => undefined);
}
