'use client'

import { authClient } from './auth-client'
import { AccountMismatchError, assertTokenIsFor, getAccessToken, getScreenUser } from './auth-token'

export interface AuthResult<T = unknown> {
  data: T | null
  /** Safe to show to the user. */
  error: string | null
  code: string | null
}

const FRIENDLY: Record<string, string> = {
  INVALID_EMAIL_OR_PASSWORD: 'That email and password do not match. Please try again.',
  INVALID_PASSWORD: 'Your current password is not right.',
  INVALID_OTP: 'That code is not right. Check the latest email and try again.',
  OTP_EXPIRED: 'That code has expired. Send a new one and try again.',
  TOO_MANY_ATTEMPTS: 'Too many tries with that code. Send a new one.',
  PASSWORD_TOO_SHORT: 'Password must be at least 8 characters',
  PASSWORD_TOO_LONG: 'Password must be 128 characters or fewer',
}

// The Neon client often keeps only the message, so recognise those too.
const CODE_BY_MESSAGE: [RegExp, string][] = [
  [/invalid otp/i, 'INVALID_OTP'],
  [/otp expired/i, 'OTP_EXPIRED'],
  [/too many attempts/i, 'TOO_MANY_ATTEMPTS'],
  [/invalid email or password/i, 'INVALID_EMAIL_OR_PASSWORD'],
  [/invalid password/i, 'INVALID_PASSWORD'],
  [/password too short/i, 'PASSWORD_TOO_SHORT'],
  [/password too long/i, 'PASSWORD_TOO_LONG'],
]

const UNEXPECTED = 'Something went wrong. Please try again in a moment.'

function describe(error: unknown): { error: string; code: string | null } {
  if (error instanceof AccountMismatchError) return { error: error.message, code: 'ACCOUNT_MISMATCH' }
  const { status, code, message } = (error ?? {}) as { status?: number; code?: string; message?: string }
  if (code && FRIENDLY[code]) return { error: FRIENDLY[code], code }
  if (status === 429) return { error: 'Too many tries. Wait a minute, then try again.', code: 'RATE_LIMITED' }
  if (message && /verification required|not verified/i.test(message)) {
    return { error: 'Please confirm your email address first.', code: 'EMAIL_NOT_VERIFIED' }
  }
  const known = message && CODE_BY_MESSAGE.find(([pattern]) => pattern.test(message))
  if (known) return { error: FRIENDLY[known[1]], code: known[1] }
  if (status && status >= 400 && status < 500 && message) return { error: message, code: code ?? null }
  return { error: UNEXPECTED, code: code ?? null }
}

// The Neon client may either return an error or throw one. Callers get one shape.
async function run<T>(call: () => Promise<{ data?: T | null; error?: unknown }>): Promise<AuthResult<T>> {
  try {
    const result = await call()
    if (result?.error) return { data: null, ...describe(result.error) }
    return { data: result?.data ?? null, error: null, code: null }
  } catch (error) {
    return { data: null, ...describe(error) }
  }
}

// Neon acts on whichever account the cookies hold, so check it is the one on screen.
async function assertSameUser() {
  const userId = getScreenUser()
  const token = await getAccessToken({ forceRefresh: true })
  if (!token) throw Object.assign(new Error('Your session has ended. Please sign in again.'), { status: 401 })
  assertTokenIsFor(token, userId)
}

/**
 * Create the account and email a code. Anyone can type someone else's address
 * here, so no password chosen at this point may ever work: the account gets a
 * random one that nobody sees, and `finishSignUp` sets the real one with the
 * code. An address that already has an account gets the same answer and also a
 * code, so its owner can carry on and nobody else learns that it exists.
 */
export async function startSignUp(input: { email: string; name: string }): Promise<AuthResult> {
  const bytes = crypto.getRandomValues(new Uint8Array(32))
  const password = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  const created = await run(() => authClient.signUp.email({ ...input, password }))
  if (created.error) return created
  return requestPasswordReset(input.email)
}

/**
 * Prove the inbox and set the password in one step. Neon then marks the email
 * confirmed, replaces any earlier password and ends every earlier session.
 * Confirming the email alone would leave an earlier password working.
 */
export async function finishSignUp(input: { email: string; otp: string; password: string; name: string }): Promise<AuthResult> {
  const { email, otp, password, name } = input
  const reset = await resetPassword({ email, otp, password })
  if (reset.error) return reset
  const signedIn = await signIn({ email, password })
  if (signedIn.error) return { ...signedIn, code: 'SIGN_IN_FAILED' }
  // The account may have been started by someone else, under another name.
  if (name) await run(() => authClient.updateUser({ name }))
  return signedIn
}

export const signIn = (input: { email: string; password: string }) =>
  run(() => authClient.signIn.email(input))

/** Leaves the page for Google. On return, AuthContext completes the session. */
export const signInWithGoogle = () =>
  run(() =>
    authClient.signIn.social({
      provider: 'google',
      callbackURL: `${window.location.origin}/tools`,
      errorCallbackURL: `${window.location.origin}/auth/login`,
    }),
  )

export const requestPasswordReset = (email: string) =>
  run(() => authClient.emailOtp.requestPasswordReset({ email }))

export const resetPassword = (input: { email: string; otp: string; password: string }) =>
  run(() => authClient.emailOtp.resetPassword(input))

/** Also signs out every other device. */
export async function changePassword(input: { currentPassword: string; newPassword: string }) {
  const result = await run(async () => {
    await assertSameUser()
    return authClient.changePassword({ ...input, revokeOtherSessions: true })
  })
  // The Neon client words a wrong current password as a failed sign-in.
  if (result.code === 'INVALID_EMAIL_OR_PASSWORD') {
    return { ...result, error: FRIENDLY.INVALID_PASSWORD, code: 'INVALID_PASSWORD' }
  }
  return result
}

export const updateName = (name: string) =>
  run(async () => {
    await assertSameUser()
    return authClient.updateUser({ name })
  })

/** How this account can sign in, such as `credential` (a password) and `google`. */
async function signInMethods(): Promise<{ id: string; providerId: string }[] | null> {
  const { data, error } = await run(() => authClient.listAccounts())
  if (error || !Array.isArray(data)) return null
  return data
}

/** False for people who only ever used Google, who have no password to change. */
export async function hasPassword(): Promise<boolean | null> {
  return (await signInMethods())?.some((method) => method.providerId === 'credential') ?? null
}

/**
 * Call for an account that has never been used. If it has both Google and a
 * password, someone may have signed up with this address before its owner arrived
 * through Google, so remove that password and end every other session. The owner
 * can set a new one with "Forgot password?". Throws if it cannot finish.
 */
export async function removeUnprovenPassword(): Promise<void> {
  const failed = () => new Error('Unable to finish setting up your account. Please try again.')
  const methods = await signInMethods()
  if (!methods) throw failed()
  const password = methods.find((method) => method.providerId === 'credential')
  if (!password || !methods.some((method) => method.providerId === 'google')) return
  const removed = await run(async () => {
    await assertSameUser()
    // This wants the record's own `id`, not the field that is also named `accountId`.
    return authClient.unlinkAccount({ accountId: password.id })
  })
  if (removed.error) throw failed()
  const ended = await run(() => authClient.revokeOtherSessions())
  if (ended.error) throw failed()
}

// The email being confirmed or reset is passed between pages in session storage,
// which keeps it out of URLs, browser history and analytics.
const PENDING_KEY = 'stacksmart-pending-email'

export interface PendingEmail {
  email: string
  /** The name typed at sign-up, or empty. */
  name: string
}

export function rememberPendingEmail(email: string, name = '') {
  try {
    sessionStorage.setItem(PENDING_KEY, JSON.stringify({ email, name }))
  } catch {
    // Storage can be blocked; the next page then asks for the email.
  }
}

export function readPendingEmail(): PendingEmail {
  try {
    const { email, name } = JSON.parse(sessionStorage.getItem(PENDING_KEY) ?? '{}')
    return { email: email ?? '', name: name ?? '' }
  } catch {
    return { email: '', name: '' }
  }
}

export function forgetPendingEmail() {
  try {
    sessionStorage.removeItem(PENDING_KEY)
  } catch {
    // Nothing was stored.
  }
}
