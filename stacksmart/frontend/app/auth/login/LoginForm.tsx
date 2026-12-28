'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { rememberPendingEmail, requestPasswordReset, signIn, signInWithGoogle } from '@/lib/auth'
import { useAuth } from '@/app/context/AuthContext'
import { AuthCard, authLinkClass, GoogleButton, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'

const NOTICES: Record<string, string> = {
  'password-reset': 'Password updated. Sign in with your new password.',
  'account-ready': 'Your account is ready. Sign in with your new password.',
  'account-deleted': 'Your account and its data have been deleted.',
}

export default function LoginForm() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState<'email' | 'google' | null>(null)
  const router = useRouter()
  const { user, isLoading, completeSignIn } = useAuth()

  // Signed in, either just now or already: the tools page is the app home.
  useEffect(() => {
    if (!isLoading && user) router.replace('/tools')
  }, [isLoading, user, router])

  // Messages from the page before this one, or from a Google sign-in that failed.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const message = NOTICES[params.get('notice') ?? '']
    if (message) setNotice(message)
    const code = params.get('error')
    if (code === 'account_not_linked') {
      setError('That email already has an account with a password. Sign in below, or use "Forgot password?" to set a new one.')
    } else if (code) {
      setError('Google sign-in did not finish. Please try again.')
    }
    if (code || params.has('notice')) window.history.replaceState(null, '', '/auth/login')
  }, [])

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError(null)
    setNotice(null)
    if (!email.trim() || !password) {
      setError('Please fill in all fields')
      return
    }

    setBusy('email')
    const address = email.trim()
    const result = await signIn({ email: address, password })
    if (result.code === 'EMAIL_NOT_VERIFIED') {
      // Knowing the password is not enough: whoever has the inbox sets it.
      rememberPendingEmail(address)
      await requestPasswordReset(address)
      router.push('/auth/verify')
      return
    }
    if (result.error) {
      setError(result.error)
      setBusy(null)
      return
    }
    try {
      // The redirect above runs once the session is loaded.
      if (await completeSignIn()) return
      setError('You are signed in, but your browser did not keep the session. Check that cookies are allowed.')
    } catch {
      setError('Something went wrong. Please try again in a moment.')
    }
    setBusy(null)
  }

  const handleGoogle = async () => {
    setError(null)
    setBusy('google')
    const result = await signInWithGoogle()
    if (result.error) {
      setError(result.error)
      setBusy(null)
    }
  }

  return (
    <AuthCard title="Welcome back" subtitle="Sign in to your account">
      {error && <Notice kind="error">{error}</Notice>}
      {notice && <Notice kind="success">{notice}</Notice>}
      <GoogleButton busy={busy === 'google'} disabled={busy !== null} onClick={handleGoogle} />
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <TextField label="Email Address" id="email" type="email" autoComplete="email" placeholder="you@example.com"
          value={email} onChange={(event) => setEmail(event.target.value)} disabled={busy !== null} />
        <TextField label="Password" id="password" type="password" autoComplete="current-password" placeholder="Enter your password"
          value={password} onChange={(event) => setPassword(event.target.value)} disabled={busy !== null} />
        <div className="flex justify-end">
          <Link href="/auth/forgot-password" className="text-sm text-primary hover:text-primary-hover transition-colors">
            Forgot password?
          </Link>
        </div>
        <SubmitButton busy={busy === 'email'} busyText="Signing in...">Sign In</SubmitButton>
      </form>
      <p className="mt-6 text-center text-text-secondary">
        Don&apos;t have an account? <Link href="/auth/signup" className={authLinkClass}>Sign up</Link>
      </p>
    </AuthCard>
  )
}
