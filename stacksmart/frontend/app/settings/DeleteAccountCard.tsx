'use client'

import { useState } from 'react'
import { useAuth } from '@/app/context/AuthContext'
import { Modal } from '@/app/components/Modal'
import { TextField } from '@/components/auth/AuthUI'
import { deleteAccount } from '@/lib/api'
import { SettingsCard } from './SettingsCard'

export default function DeleteAccountCard() {
  const { user, account, endDeletedSession } = useAuth()
  const [isOpen, setIsOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const [isDeleting, setIsDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // The email stands in if the username could not be loaded.
  const phrase = account?.username ?? user?.email ?? ''
  const matches = phrase !== '' && typed.trim().toLowerCase() === phrase.toLowerCase()

  const close = () => {
    setIsOpen(false)
    setTyped('')
    setError(null)
  }

  const handleDelete = async () => {
    if (!user || !matches || isDeleting) return
    setIsDeleting(true)
    setError(null)
    try {
      await deleteAccount(user.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Your account was not deleted. Please try again.')
      setIsDeleting(false)
      return
    }
    await endDeletedSession()
  }

  return (
    <SettingsCard title="Delete account" danger
      description="Removes your account, financial profile, loans, plans and feedback. This cannot be undone.">
      <button type="button" onClick={() => setIsOpen(true)}
        className="min-h-11 rounded-lg border border-destructive/50 px-5 py-2 text-sm font-semibold text-red-400 hover:bg-destructive/10">
        Delete my account
      </button>
      <Modal
        isOpen={isOpen}
        title="Delete your account?"
        description="Everything you have saved will be removed for good."
        confirmText="Delete for good"
        loadingText="Deleting..."
        isDangerous
        isLoading={isDeleting}
        confirmDisabled={!matches}
        onConfirm={() => void handleDelete()}
        onCancel={close}
      >
        <form onSubmit={(event) => { event.preventDefault(); void handleDelete() }}>
          <TextField label={`Type ${phrase} to confirm`} autoComplete="off" autoCapitalize="none" spellCheck={false}
            value={typed} onChange={(event) => setTyped(event.target.value)} disabled={isDeleting} />
        </form>
        {error && <p role="alert" className="mt-3 text-sm text-red-400">{error}</p>}
      </Modal>
    </SettingsCard>
  )
}
