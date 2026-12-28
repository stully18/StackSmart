'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { rememberPendingEmail, signInWithGoogle, signUp } from '@/lib/auth'
import { useAuth } from '@/app/context/AuthContext'
import { AuthCard, authLinkClass, GoogleButton, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'

type PasswordStrength = 'weak' | 'good' | 'strong'

export default function SignUpForm() {
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState<'email' | 'google' | null>(null)
  const router = useRouter()
  const { user, isLoading } = useAuth()

  useEffect(() => {
    if (!isLoading && user) router.replace('/tools')
  }, [isLoading, user, router])

  // Calculate password strength
  const getPasswordStrength = (pwd: string): PasswordStrength => {
    if (!pwd) return 'weak'

    const hasUpperCase = /[A-Z]/.test(pwd)
    const hasLowerCase = /[a-z]/.test(pwd)
    const hasNumbers = /[0-9]/.test(pwd)
    const hasSpecialChar = /[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?]/.test(pwd)
    const isLongEnough = pwd.length >= 12

    // Weak: less than 12 chars OR missing uppercase/lowercase OR missing numbers
    if (pwd.length < 12 || !hasUpperCase || !hasLowerCase || !hasNumbers) {
      return 'weak'
    }

    // Strong: 12+ chars AND all criteria met
    if (isLongEnough && hasUpperCase && hasLowerCase && hasNumbers && hasSpecialChar) {
      return 'strong'
    }

    // Good: 12+ chars AND has uppercase/lowercase AND has numbers OR special chars
    if (isLongEnough && hasUpperCase && hasLowerCase && (hasNumbers || hasSpecialChar)) {
      return 'good'
    }

    return 'weak'
  }

  const passwordStrength = getPasswordStrength(password)

  // Get strength bar color
  const getStrengthColor = (): string => {
    switch (passwordStrength) {
      case 'weak':
        return 'bg-destructive'
      case 'good':
        return 'bg-warning'
      case 'strong':
        return 'bg-success'
    }
  }

  // Get strength text and color
  const getStrengthLabel = (): [string, string] => {
    switch (passwordStrength) {
      case 'weak':
        return ['Weak', 'text-destructive']
      case 'good':
        return ['Good', 'text-warning']
      case 'strong':
        return ['Strong', 'text-success']
    }
  }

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

    if (!password) {
      newErrors.password = 'Password is required'
    } else if (password.length < 8) {
      newErrors.password = 'Password must be at least 8 characters'
    } else if (password.length > 128) {
      newErrors.password = 'Password must be 128 characters or fewer'
    }

    if (!confirmPassword) {
      newErrors.confirmPassword = 'Please confirm your password'
    } else if (password !== confirmPassword) {
      newErrors.confirmPassword = 'Passwords do not match'
    }

    setErrors(newErrors)
    return Object.keys(newErrors).length === 0
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!validateForm()) return

    setBusy('email')
    const address = email.trim()
    const result = await signUp({ email: address, password, name: fullName.trim() })
    if (result.error) {
      setErrors({ submit: result.error })
      setBusy(null)
      return
    }
    // Neon emails a code. An address that already has an account gets the same
    // answer, so this page never reveals who has signed up.
    rememberPendingEmail(address)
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

  const [strength, strengthLabel] = getStrengthLabel()
  const strengthWidth =
    passwordStrength === 'weak' ? 'w-1/3' : passwordStrength === 'good' ? 'w-2/3' : 'w-full'

  return (
    <AuthCard title="Create your account" subtitle="Free to use. No bank login needed.">
      {errors.submit && <Notice kind="error">{errors.submit}</Notice>}
      <GoogleButton busy={busy === 'google'} disabled={busy !== null} onClick={handleGoogle} />
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <TextField label="Full Name" id="fullName" autoComplete="name" placeholder="John Doe" error={errors.fullName}
          value={fullName} onChange={(e) => setFullName(e.target.value)} disabled={busy !== null} />
        <TextField label="Email Address" id="email" type="email" autoComplete="email" placeholder="you@example.com" error={errors.email}
          value={email} onChange={(e) => setEmail(e.target.value)} disabled={busy !== null} />
        <div>
          <TextField label="Password" id="password" type="password" autoComplete="new-password" placeholder="Enter your password" error={errors.password}
            value={password} onChange={(e) => setPassword(e.target.value)} disabled={busy !== null} />
          {password && (
            <div className="mt-3">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-medium text-text-secondary">Password strength:</span>
                <span className={`text-xs font-semibold ${strengthLabel}`}>{strength}</span>
              </div>
              <div className="w-full bg-surface-elevated rounded-full h-1.5 overflow-hidden">
                <div className={`h-full ${getStrengthColor()} transition-all duration-300 ${strengthWidth}`} />
              </div>
            </div>
          )}
        </div>
        <TextField label="Confirm Password" id="confirmPassword" type="password" autoComplete="new-password" placeholder="Confirm your password" error={errors.confirmPassword}
          value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} disabled={busy !== null} />
        <SubmitButton busy={busy === 'email'} busyText="Creating account...">Sign Up</SubmitButton>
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
