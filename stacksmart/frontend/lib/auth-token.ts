import { authClient } from './auth-client'

// Neon tokens last 15 minutes. Keep one in memory and replace it a minute early.
const EXPIRY_MARGIN_MS = 60_000

let cached: { token: string; expiresAt: number } | null = null
let pending: Promise<string | null> | null = null
let generation = 0

function claims(token: string): { exp?: unknown; sub?: unknown } {
  try {
    return JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))) ?? {}
  } catch {
    return {}
  }
}

export function tokenExpiry(token: string): number {
  const { exp } = claims(token)
  return typeof exp === 'number' ? exp * 1000 : 0
}

// Tabs share one sign-in, so another tab can switch accounts under this one.
// Remember whose account is on screen, and never act for anyone else.
let screenUserId: string | null = null
let onMismatch: () => void = () => {}

export const getScreenUser = () => screenUserId

export function setScreenUser(userId: string | null) {
  screenUserId = userId
}

/** What to do when the sign-in no longer matches the screen. Returns an undo. */
export function onAccountMismatch(handler: () => void): () => void {
  onMismatch = handler
  return () => {
    if (onMismatch === handler) onMismatch = () => {}
  }
}

export class AccountMismatchError extends Error {
  constructor() {
    super('You are now signed in to a different account in this browser, so nothing was changed.')
    // The TypeScript target is ES5, which otherwise loses the subclass.
    Object.setPrototypeOf(this, AccountMismatchError.prototype)
    this.name = 'AccountMismatchError'
  }
}

/** Drop the token, reload the session, and return the error to throw. */
export function accountMismatch(): AccountMismatchError {
  clearAccessToken()
  onMismatch()
  return new AccountMismatchError()
}

/** Throws unless the token, the screen and the user who started the action all agree. */
export function assertTokenIsFor(token: string, userId: string | null) {
  if (!userId || userId !== screenUserId || claims(token).sub !== userId) throw accountMismatch()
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
