'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { rememberPendingEmail, requestPasswordReset } from '@/lib/auth'
import { AuthCard, authLinkClass, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const router = useRouter()

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError(null)
    const address = email.trim()
    if (!address) return setError('Please enter your email address')

    setIsLoading(true)
    const result = await requestPasswordReset(address)
    if (result.error) {
      setError(result.error)
      setIsLoading(false)
      return
    }
    rememberPendingEmail(address)
    router.push('/auth/reset-password')
  }

  return (
    <AuthCard title="Reset your password" subtitle="Enter your email and we'll send you a 6-digit code.">
      {error && <Notice kind="error">{error}</Notice>}
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <TextField label="Email Address" id="email" type="email" autoComplete="email" placeholder="you@example.com"
          value={email} onChange={(event) => setEmail(event.target.value)} disabled={isLoading} />
        <SubmitButton busy={isLoading} busyText="Sending...">Send code</SubmitButton>
      </form>
      <p className="mt-6 text-center text-sm">
        <Link href="/auth/login" className={authLinkClass}>Back to sign in</Link>
      </p>
    </AuthCard>
  )
}
