'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { finishSignUp, forgetPendingEmail, readPendingEmail, requestPasswordReset, type PendingEmail } from '@/lib/auth'
import { useAuth } from '@/app/context/AuthContext'
import { AuthCard, authLinkClass, CodeField, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'
import PasswordStrength from '@/components/auth/PasswordStrength'

/** The last step of sign-up: the emailed code and the password are sent together. */
export default function FinishSignUpPage() {
  const router = useRouter()
  const { user, isLoading, completeSignIn } = useAuth()
  const [pending, setPending] = useState<PendingEmail>({ email: '', name: '' })
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    const stored = readPendingEmail()
    setPending(stored)
    setEmail(stored.email)
  }, [])

  useEffect(() => {
    if (!isLoading && user) router.replace('/tools')
  }, [isLoading, user, router])

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError(null)
    setNotice(null)
    if (!email.trim()) return setError('Please enter your email address')
    if (code.length !== 6) return setError('Enter the 6-digit code from the email')
    if (password.length < 8) return setError('Password must be at least 8 characters')
    if (password.length > 128) return setError('Password must be 128 characters or fewer')
    if (password !== confirmPassword) return setError('Passwords do not match')

    setBusy(true)
    const result = await finishSignUp({ email: email.trim(), otp: code, password, name: pending.name })
    if (result.error && result.code !== 'SIGN_IN_FAILED') {
      setError(result.error)
      setBusy(false)
      return
    }
    forgetPendingEmail()
    try {
      if (!result.error && (await completeSignIn())) return
    } catch {
      // The password is set, but not signed in: the sign-in page finishes the job.
    }
    router.replace('/auth/login?notice=account-ready')
  }

  const handleResend = async () => {
    setError(null)
    setNotice(null)
    if (!email.trim()) return setError('Please enter your email address')
    setSending(true)
    const result = await requestPasswordReset(email.trim())
    if (result.error) setError(result.error)
    else setNotice('We sent a new code. Older codes no longer work.')
    setSending(false)
  }

  return (
    <AuthCard
      title="Check your email"
      subtitle={pending.email
        ? <>Enter the code we sent to <span className="break-all text-text-primary">{pending.email}</span> and choose a password.</>
        : 'Enter your email, the code we sent you and a password.'}
    >
      {error && <Notice kind="error">{error}</Notice>}
      {notice && <Notice kind="success">{notice}</Notice>}
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {/* Kept in the form when known, so password managers save the right email. */}
        <div className={pending.email ? 'sr-only' : undefined}>
          <TextField label="Email Address" id="email" type="email" autoComplete="username" placeholder="you@example.com"
            value={email} onChange={(event) => setEmail(event.target.value)} disabled={busy}
            readOnly={Boolean(pending.email)} tabIndex={pending.email ? -1 : undefined} />
        </div>
        <div>
          <CodeField value={code} onChange={setCode} disabled={busy} />
          <p className="mt-1 text-sm text-text-secondary">Use the code from the password reset email. It lasts 5 minutes.</p>
        </div>
        <div>
          <TextField label="Password" id="password" type="password" autoComplete="new-password" hint="At least 8 characters"
            value={password} onChange={(event) => setPassword(event.target.value)} disabled={busy} />
          <PasswordStrength password={password} />
        </div>
        <TextField label="Confirm Password" id="confirmPassword" type="password" autoComplete="new-password"
          value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} disabled={busy} />
        <SubmitButton busy={busy} busyText="Setting up...">Finish sign up</SubmitButton>
      </form>
      <p className="mt-6 text-center text-sm text-text-secondary">
        No email? Check spam, or{' '}
        <button type="button" onClick={handleResend} disabled={sending || busy} className={`${authLinkClass} disabled:opacity-60`}>
          {sending ? 'sending...' : 'send a new code'}
        </button>
        .
      </p>
      <p className="mt-3 text-center text-sm text-text-secondary">
        Already have an account? <Link href="/auth/login" className={authLinkClass}>Sign in</Link>
      </p>
    </AuthCard>
  )
}
