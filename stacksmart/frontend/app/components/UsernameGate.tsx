'use client'

import { useEffect } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { needsUsername } from '@/lib/username'
import { useAuth } from '@/app/context/AuthContext'

/** Sends a signed-in user without a username to choose one, however they signed in. */
export default function UsernameGate({ children }: { children: React.ReactNode }) {
  const { user, account, isLoading } = useAuth()
  const pathname = usePathname() ?? '/'
  const router = useRouter()
  const blocked = !isLoading && Boolean(user && account && !account.username) && needsUsername(pathname)

  useEffect(() => {
    if (blocked) router.replace('/auth/username')
  }, [blocked, router])

  if (blocked) {
    return <main className="min-h-screen flex items-center justify-center"><p role="status" className="text-text-secondary">Loading...</p></main>
  }
  return <>{children}</>
}
