'use client'

import { useState } from 'react'
import { useAuth } from '@/app/context/AuthContext'
import { updateName } from '@/lib/auth'
import { SubmitButton, TextField } from '@/components/auth/AuthUI'
import { SettingsCard, type Message } from './SettingsCard'

export default function ProfileCard() {
  const { user, account, refreshUser } = useAuth()
  const [fullName, setFullName] = useState(user?.name ?? '')
  const [isLoading, setIsLoading] = useState(false)
  const [message, setMessage] = useState<Message>(null)

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    const name = fullName.trim()
    if (!name) {
      setMessage({ type: 'error', text: 'Please enter your name' })
      return
    }
    setIsLoading(true)
    setMessage(null)
    const { error } = await updateName(name)
    if (error) {
      setMessage({ type: 'error', text: error })
    } else {
      setMessage({ type: 'success', text: 'Name updated' })
      // The name is saved either way; this only updates the copy on screen.
      await refreshUser().catch(() => undefined)
    }
    setIsLoading(false)
  }

  return (
    <SettingsCard title="Account" message={message}>
      <dl className="mb-6 grid gap-4 sm:grid-cols-2">
        <div className="min-w-0">
          <dt className="text-sm font-medium text-text-secondary">Username</dt>
          <dd className="mt-1 break-all text-text-primary">{account?.username ?? 'Not available right now'}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-sm font-medium text-text-secondary">Email</dt>
          <dd className="mt-1 break-all text-text-primary">{user?.email}</dd>
        </div>
      </dl>
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <TextField label="Full Name" autoComplete="name" maxLength={120} value={fullName}
          onChange={(event) => setFullName(event.target.value)} disabled={isLoading} />
        <SubmitButton busy={isLoading} busyText="Updating...">Update name</SubmitButton>
      </form>
    </SettingsCard>
  )
}
