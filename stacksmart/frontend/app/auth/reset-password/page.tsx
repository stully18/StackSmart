'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { forgetPendingEmail, readPendingEmail, resetPassword } from '@/lib/auth'
import { AuthCard, authLinkClass, CodeField, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'

export default function ResetPasswordPage() {
  const [email, setEmail] = useState('')
  const [knowsEmail, setKnowsEmail] = useState(false)
  const [code, setCode] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const router = useRouter()

  useEffect(() => {
    const pending = readPendingEmail().email
    setEmail(pending)
    setKnowsEmail(Boolean(pending))
  }, [])

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError(null)
    if (!email.trim() || !newPassword || !confirmPassword) return setError('Please fill in all fields')
    if (code.length !== 6) return setError('Enter the 6-digit code from the email')
    if (newPassword.length < 8) return setError('Password must be at least 8 characters')
    if (newPassword !== confirmPassword) return setError('Passwords do not match')

    setIsLoading(true)
    const result = await resetPassword({ email: email.trim(), otp: code, password: newPassword })
    if (result.error) {
      setError(result.error)
      setIsLoading(false)
      return
    }
    forgetPendingEmail()
    router.replace('/auth/login?notice=password-reset')
  }

  return (
    <AuthCard
      title="Set a new password"
      subtitle={knowsEmail ? <>If <span className="break-all text-text-primary">{email}</span> has an account, a code is on its way.</> : 'Enter the code we emailed you.'}
    >
      {error && <Notice kind="error">{error}</Notice>}
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        {!knowsEmail && (
          <TextField label="Email Address" id="email" type="email" autoComplete="email" placeholder="you@example.com"
            value={email} onChange={(event) => setEmail(event.target.value)} disabled={isLoading} />
        )}
        <CodeField value={code} onChange={setCode} disabled={isLoading} />
        <TextField label="New Password" id="newPassword" type="password" autoComplete="new-password" hint="At least 8 characters"
          value={newPassword} onChange={(event) => setNewPassword(event.target.value)} disabled={isLoading} />
        <TextField label="Confirm Password" id="confirmPassword" type="password" autoComplete="new-password"
          value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} disabled={isLoading} />
        <SubmitButton busy={isLoading} busyText="Updating...">Update Password</SubmitButton>
      </form>
      <p className="mt-6 text-center text-sm text-text-secondary">
        The code lasts 5 minutes. <Link href="/auth/forgot-password" className={authLinkClass}>Send a new one</Link>
      </p>
    </AuthCard>
  )
}
