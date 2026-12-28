'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { ApiError, saveUsername } from '@/lib/api'
import { usernameProblem, USERNAME_HINT } from '@/lib/username'
import { useAuth } from '@/app/context/AuthContext'
import { AuthCard, authLinkClass, Notice, SubmitButton, TextField } from '@/components/auth/AuthUI'

export default function ChooseUsernamePage() {
  const router = useRouter()
  const { user, account, accountError, isLoading, reloadAccount, setAccount, signOut } = useAuth()
  const [username, setUsername] = useState('')
  const [fieldError, setFieldError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (isLoading) return
    if (!user) router.replace('/auth/login')
    else if (account?.username) router.replace('/tools')
  }, [isLoading, user, account, router])

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!account) return // Setup is not finished; the notice offers another try.
    setError(null)
    const wanted = username.trim()
    const problem = usernameProblem(wanted)
    setFieldError(problem ?? undefined)
    if (problem) return

    setBusy(true)
    try {
      setAccount(await saveUsername(wanted))
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setFieldError('That username is taken. Try another one.')
      else setError(err instanceof Error ? err.message : 'Unable to save your username. Please try again.')
      setBusy(false)
    }
  }

  const handleSignOut = async () => {
    try {
      await signOut()
    } catch {
      setError('Unable to sign out. Please try again.')
    }
  }

  if (isLoading || !user || account?.username) {
    return <p role="status" className="text-text-secondary">Loading...</p>
  }

  return (
    <AuthCard title="Choose a username" subtitle="One last step. This is your name on StackSmart.">
      {error && <Notice kind="error">{error}</Notice>}
      {!account && accountError && (
        <Notice kind="error">
          {accountError}{' '}
          <button type="button" onClick={() => void reloadAccount()} className="underline">Try again</button>
        </Notice>
      )}
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <TextField label="Username" id="username" autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={20}
          placeholder="e.g. sam_1" hint={USERNAME_HINT} error={fieldError}
          value={username} onChange={(event) => { setUsername(event.target.value); setFieldError(undefined) }} disabled={busy || !account} />
        <SubmitButton busy={busy} busyText="Saving...">Continue</SubmitButton>
      </form>
      <p className="mt-6 text-center text-sm text-text-secondary">
        Signed in as <span className="inline-block max-w-full break-all align-bottom">{user.email}</span>.{' '}
        <button type="button" onClick={handleSignOut} className={authLinkClass}>Sign out</button>
      </p>
    </AuthCard>
  )
}
