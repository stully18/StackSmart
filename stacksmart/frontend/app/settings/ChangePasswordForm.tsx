'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { changePassword, hasPassword } from '@/lib/auth'
import { authLinkClass, SubmitButton, TextField } from '@/components/auth/AuthUI'
import { SettingsCard, type Message } from './SettingsCard'

export default function ChangePasswordForm() {
  const [passwordExists, setPasswordExists] = useState<boolean | null>(null)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [message, setMessage] = useState<Message>(null)

  useEffect(() => {
    let isMounted = true
    void hasPassword().then((result) => {
      if (isMounted) setPasswordExists(result)
    })
    return () => {
      isMounted = false
    }
  }, [])

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    const problem =
      !currentPassword || !newPassword || !confirmPassword ? 'Please fill in all password fields'
      : newPassword.length < 8 ? 'Password must be at least 8 characters'
      : newPassword !== confirmPassword ? 'Passwords do not match'
      : null
    if (problem) {
      setMessage({ type: 'error', text: problem })
      return
    }

    setIsLoading(true)
    setMessage(null)
    const { error } = await changePassword({ currentPassword, newPassword })
    if (error) {
      setMessage({ type: 'error', text: error })
    } else {
      setMessage({ type: 'success', text: 'Password changed. Other devices have been signed out.' })
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
    }
    setIsLoading(false)
  }

  if (passwordExists === false) {
    return (
      <SettingsCard title="Password">
        <p className="text-sm text-text-secondary">
          You sign in with Google, so there is no password on this account. To add one, sign out and use{' '}
          <Link href="/auth/forgot-password" className={authLinkClass}>reset password</Link>.
        </p>
      </SettingsCard>
    )
  }

  return (
    <SettingsCard title="Change password" message={message}>
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <TextField label="Current Password" type="password" autoComplete="current-password"
          value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} disabled={isLoading} />
        <TextField label="New Password" type="password" autoComplete="new-password" hint="At least 8 characters"
          value={newPassword} onChange={(event) => setNewPassword(event.target.value)} disabled={isLoading} />
        <TextField label="Confirm Password" type="password" autoComplete="new-password"
          value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} disabled={isLoading} />
        <SubmitButton busy={isLoading} busyText="Updating...">Change Password</SubmitButton>
      </form>
    </SettingsCard>
  )
}
