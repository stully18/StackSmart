'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { rememberPendingEmail, signInWithGoogle, startSignUp } from '@/lib/auth'
import { useAuth } from '@/app/context/AuthContext'
import { AuthCard, authLinkClass, GoogleButton, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'

export default function SignUpForm() {
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState<'email' | 'google' | null>(null)
  const router = useRouter()
  const { user, isLoading } = useAuth()

  useEffect(() => {
    if (!isLoading && user) router.replace('/tools')
  }, [isLoading, user, router])

  // Validate email format
  const isValidEmail = (email: string): boolean => {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
  }

  // Validate all form fields
  const validateForm = (): boolean => {
    const newErrors: Record<string, string> = {}

    if (!fullName.trim()) {
      newErrors.fullName = 'Full name is required'
    }

    if (!email.trim()) {
      newErrors.email = 'Email is required'
    } else if (!isValidEmail(email.trim())) {
      newErrors.email = 'Please enter a valid email address'
    }

    setErrors(newErrors)
    return Object.keys(newErrors).length === 0
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!validateForm()) return

    setBusy('email')
    const address = email.trim()
    const name = fullName.trim()
    const result = await startSignUp({ email: address, name })
    if (result.error) {
      setErrors({ submit: result.error })
      setBusy(null)
      return
    }
    // Every address is emailed a code and sees the same next step, new or not. The
    // password is chosen there, once the code shows whose inbox it is.
    rememberPendingEmail(address, name)
    router.push('/auth/verify')
  }

  const handleGoogle = async () => {
    setErrors({})
    setBusy('google')
    const result = await signInWithGoogle()
    if (result.error) {
      setErrors({ submit: result.error })
      setBusy(null)
    }
  }

  return (
    <AuthCard title="Create your account" subtitle="Free to use. No bank login needed.">
      {errors.submit && <Notice kind="error">{errors.submit}</Notice>}
      <GoogleButton busy={busy === 'google'} disabled={busy !== null} onClick={handleGoogle} />
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <TextField label="Full Name" id="fullName" autoComplete="name" placeholder="John Doe" error={errors.fullName}
          value={fullName} onChange={(e) => setFullName(e.target.value)} disabled={busy !== null} />
        <TextField label="Email Address" id="email" type="email" autoComplete="email" placeholder="you@example.com" error={errors.email}
          value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy !== null} />
        <SubmitButton busy={busy === 'email'} busyText="Sending code...">Continue</SubmitButton>
      </form>
      <p className="mt-4 text-center text-xs text-text-secondary">
        By signing up you agree to the <Link href="/terms" className="underline hover:text-text-primary">Terms</Link> and{' '}
        <Link href="/privacy" className="underline hover:text-text-primary">Privacy Policy</Link>.
      </p>
      <p className="mt-6 text-center text-text-secondary">
        Already have an account? <Link href="/auth/login" className={authLinkClass}>Sign in</Link>
      </p>
    </AuthCard>
  )
}
