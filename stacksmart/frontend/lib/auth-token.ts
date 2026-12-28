import { authClient } from './auth-client'

// Neon tokens last 15 minutes. Keep one in memory and replace it a minute early.
const EXPIRY_MARGIN_MS = 60_000

let cached: { token: string; expiresAt: number } | null = null
let pending: Promise<string | null> | null = null
let generation = 0

export function tokenExpiry(token: string): number {
  try {
    const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const { exp } = JSON.parse(atob(payload))
    return typeof exp === 'number' ? exp * 1000 : 0
  } catch {
    return 0
  }
}

/** Forget the token. Call whenever the signed-in account may have changed. */
export function clearAccessToken() {
  generation += 1
  cached = null
  pending = null
}

/** A valid token, or null when nobody is signed in. Throws if sign-in is unreachable. */
export async function getAccessToken({ forceRefresh = false } = {}): Promise<string | null> {
  if (forceRefresh) cached = null
  if (cached && cached.expiresAt - EXPIRY_MARGIN_MS > Date.now()) return cached.token
  if (pending) return pending

  const startedIn = generation
  const request: Promise<string | null> = (async () => {
    try {
      const { data, error } = await authClient.token()
      if (error) {
        if (error.status === 401) return null
        throw new Error('Unable to check your sign-in. Please try again shortly.')
      }
      const token = data?.token ?? null
      // Signing out or switching account while this was in flight makes it stale.
      if (startedIn !== generation) return null
      if (token) cached = { token, expiresAt: tokenExpiry(token) }
      return token
    } catch (error) {
      if ((error as { status?: number })?.status === 401) return null
      throw new Error('Unable to check your sign-in. Please try again shortly.')
    }
  })()
  pending = request
  try {
    return await request
  } finally {
    if (pending === request) pending = null
  }
}
