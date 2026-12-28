'use client'

import { authClient } from './auth-client'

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

export const signUp = (input: { email: string; password: string; name: string }) =>
  run(() => authClient.signUp.email(input))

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

/** Confirms the emailed code, which also signs the user in. */
export const verifyEmail = (email: string, otp: string) =>
  run(() => authClient.emailOtp.verifyEmail({ email, otp }))

export const sendVerificationCode = (email: string) =>
  run(() => authClient.emailOtp.sendVerificationOtp({ email, type: 'email-verification' }))

export const requestPasswordReset = (email: string) =>
  run(() => authClient.emailOtp.requestPasswordReset({ email }))

export const resetPassword = (input: { email: string; otp: string; password: string }) =>
  run(() => authClient.emailOtp.resetPassword(input))

/** Also signs out every other device. */
export async function changePassword(input: { currentPassword: string; newPassword: string }) {
  const result = await run(() => authClient.changePassword({ ...input, revokeOtherSessions: true }))
  // The Neon client words a wrong current password as a failed sign-in.
  if (result.code === 'INVALID_EMAIL_OR_PASSWORD') {
    return { ...result, error: FRIENDLY.INVALID_PASSWORD, code: 'INVALID_PASSWORD' }
  }
  return result
}

export const updateName = (name: string) => run(() => authClient.updateUser({ name }))

/** False for people who only ever used Google, who have no password to change. */
export async function hasPassword(): Promise<boolean | null> {
  const { data, error } = await run(() => authClient.listAccounts())
  if (error || !Array.isArray(data)) return null
  return data.some((account: { providerId?: string }) => account.providerId === 'credential')
}

// The email being verified or reset is passed between pages in session storage,
// which keeps it out of URLs, browser history and analytics.
const PENDING_EMAIL_KEY = 'stacksmart-pending-email'

export function rememberPendingEmail(email: string) {
  try {
    sessionStorage.setItem(PENDING_EMAIL_KEY, email)
  } catch {
    // Storage can be blocked; the next page then asks for the email.
  }
}

export function readPendingEmail(): string {
  try {
    return sessionStorage.getItem(PENDING_EMAIL_KEY) ?? ''
  } catch {
    return ''
  }
}

export function forgetPendingEmail() {
  try {
    sessionStorage.removeItem(PENDING_EMAIL_KEY)
  } catch {
    // Nothing stored.
  }
}
