'use client'

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { authClient } from '@/lib/auth-client'
import { clearAccessToken } from '@/lib/auth-token'
import { fetchMe, logAppEvent } from '@/lib/api'
import type { AccountInfo } from '@/types'

export interface AuthUser {
  id: string
  email: string
  name: string
}

interface AuthContextType {
  user: AuthUser | null
  /** Username and admin flag from the StackSmart API; null until it has answered. */
  account: AccountInfo | null
  accountError: string | null
  /** True until we know who is signed in. Pages must wait for this before redirecting. */
  isLoading: boolean
  /** Read the session again after signing in, and record the sign-in. */
  completeSignIn: () => Promise<AuthUser | null>
  refreshUser: () => Promise<AuthUser | null>
  reloadAccount: () => Promise<void>
  setAccount: (account: AccountInfo) => void
  signOut: () => Promise<void>
  /** Clear this browser's session after the account itself has been deleted. */
  endDeletedSession: () => Promise<void>
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

// Hold the first paint for the account check only this long, so a slow API
// cannot keep the calculators, which do not need it, on a spinner.
const ACCOUNT_WAIT_MS = 4000
const withinAccountWait = (work: Promise<void>) =>
  Promise.race([work, new Promise<void>((resolve) => setTimeout(resolve, ACCOUNT_WAIT_MS))])

const GOOGLE_RETURN_PARAM = 'neon_auth_session_verifier'

// The Neon client remembers the session for a while. `fresh` skips that copy,
// which would hide a sign-out made in another tab.
async function readSession({ fresh = false } = {}): Promise<AuthUser | null> {
  const { data, error } = await authClient.getSession(
    fresh ? { fetchOptions: { headers: { 'X-Force-Fetch': 'true' } } } : undefined,
  )
  if (error) throw error
  const user = data?.user
  return user ? { id: user.id, email: user.email, name: user.name ?? '' } : null
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [account, setAccount] = useState<AccountInfo | null>(null)
  const [accountError, setAccountError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const userId = useRef<string | null>(null)

  const applyUser = useCallback((next: AuthUser | null) => {
    if ((next?.id ?? null) !== userId.current) {
      // A different account: drop everything that belonged to the last one.
      clearAccessToken()
      setAccount(null)
      setAccountError(null)
      userId.current = next?.id ?? null
    }
    setUser(next)
  }, [])

  const reloadAccount = useCallback(async () => {
    const requestedFor = userId.current
    if (!requestedFor) return
    try {
      const next = await fetchMe()
      if (userId.current !== requestedFor) return
      setAccount(next)
      setAccountError(null)
    } catch (error) {
      if (userId.current !== requestedFor) return
      setAccountError(error instanceof Error ? error.message : 'Unable to load your account.')
    }
  }, [])

  const refreshUser = useCallback(async () => {
    const next = await readSession({ fresh: true })
    applyUser(next)
    return next
  }, [applyUser])

  const completeSignIn = useCallback(async () => {
    clearAccessToken()
    // Pages redirect once loading ends, so finish the account check first. That
    // way a new user goes straight to the username step.
    setIsLoading(true)
    try {
      const next = await refreshUser()
      if (next) await withinAccountWait(reloadAccount().then(() => void logAppEvent('sign_in')))
      return next
    } finally {
      setIsLoading(false)
    }
  }, [refreshUser, reloadAccount])

  // Find out who is signed in, once, before any page decides to redirect.
  useEffect(() => {
    let isMounted = true

    const start = async () => {
      const returningFromGoogle = new URLSearchParams(window.location.search).has(GOOGLE_RETURN_PARAM)
      let next: AuthUser | null = null
      try {
        next = await readSession()
      } catch {
        // One retry covers a brief network drop without signing the user out.
        try {
          next = await readSession()
        } catch (error) {
          console.error('[AuthContext] Could not read the session:', error)
        }
      }
      if (!isMounted) return
      applyUser(next)
      if (next) {
        const loaded = reloadAccount().then(() => {
          if (returningFromGoogle) void logAppEvent('sign_in')
        })
        await withinAccountWait(loaded)
      }
      if (isMounted) setIsLoading(false)
    }

    void start()
    return () => {
      isMounted = false
    }
  }, [applyUser, reloadAccount])

  // Notice a sign-out or account switch made in another tab.
  useEffect(() => {
    if (isLoading) return
    const recheck = async () => {
      if (document.visibilityState !== 'visible') return
      const before = userId.current
      try {
        const next = await readSession({ fresh: true })
        if (userId.current !== before) return
        applyUser(next)
        if (next && next.id !== before) void reloadAccount()
      } catch {
        // Offline or a brief failure: keep the current view.
      }
    }
    document.addEventListener('visibilitychange', recheck)
    return () => document.removeEventListener('visibilitychange', recheck)
  }, [isLoading, applyUser, reloadAccount])

  const signOut = useCallback(async () => {
    // Recorded first, while there is still a token to send with it.
    if (userId.current) await logAppEvent('sign_out')
    const { error } = await authClient.signOut()
    if (error) throw error
    applyUser(null)
  }, [applyUser])

  const endDeletedSession = useCallback(async () => {
    try {
      await authClient.signOut()
    } catch {
      // The account is gone, so Neon may no longer know this session.
    }
    clearAccessToken()
    // A full page load, so nothing about the old account stays in memory.
    window.location.replace('/auth/login?notice=account-deleted')
  }, [])

  return (
    <AuthContext.Provider
      value={{ user, account, accountError, isLoading, completeSignIn, refreshUser, reloadAccount, setAccount, signOut, endDeletedSession }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (context === undefined) {
    throw new Error('useAuth must be used within AuthProvider')
  }
  return context
}
