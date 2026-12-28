import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Settings',
  description: 'Manage your StackSmart account — update your profile, change your password or delete your account.',
}

export default function Layout({ children }: { children: React.ReactNode }) {
  return children
}
