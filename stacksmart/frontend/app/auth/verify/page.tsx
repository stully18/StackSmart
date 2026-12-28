'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { forgetPendingEmail, readPendingEmail, sendVerificationCode, verifyEmail } from '@/lib/auth'
import { useAuth } from '@/app/context/AuthContext'
import { AuthCard, authLinkClass, CodeField, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'

export default function VerifyEmailPage() {
  const router = useRouter()
  const { user, isLoading, completeSignIn } = useAuth()
  const [email, setEmail] = useState('')
  const [knowsEmail, setKnowsEmail] = useState(false)
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    const pending = readPendingEmail()
    setEmail(pending)
    setKnowsEmail(Boolean(pending))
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

    setBusy(true)
    const result = await verifyEmail(email.trim(), code)
    if (result.error) {
      setError(result.error)
      setBusy(false)
      return
    }
    forgetPendingEmail()
    try {
      if (await completeSignIn()) return
    } catch {
      // Verified, but not signed in: the sign-in page finishes the job.
    }
    router.replace('/auth/login')
  }

  const handleResend = async () => {
    setError(null)
    setNotice(null)
    if (!email.trim()) return setError('Please enter your email address')
    setSending(true)
    const result = await sendVerificationCode(email.trim())
    if (result.error) setError(result.error)
    else setNotice('We sent a new code. Older codes no longer work.')
    setSending(false)
  }

  return (
    <AuthCard
      title="Check your email"
      subtitle={knowsEmail ? <>Enter the code we sent to <span className="break-all text-text-primary">{email}</span></> : 'Enter your email and the code we sent you.'}
    >
      {error && <Notice kind="error">{error}</Notice>}
      {notice && <Notice kind="success">{notice}</Notice>}
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {!knowsEmail && (
          <TextField label="Email Address" id="email" type="email" autoComplete="email" placeholder="you@example.com"
            value={email} onChange={(event) => setEmail(event.target.value)} disabled={busy} />
        )}
        <CodeField value={code} onChange={setCode} disabled={busy} />
        <SubmitButton busy={busy} busyText="Checking...">Confirm email</SubmitButton>
      </form>
      <p className="mt-6 text-center text-sm text-text-secondary">
        The code lasts 5 minutes. Not there? Check spam, or{' '}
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
