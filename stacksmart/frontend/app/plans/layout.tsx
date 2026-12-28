import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'My plans',
  description: 'Investment plans you have generated with StackSmart.',
}

export default function Layout({ children }: { children: React.ReactNode }) {
  return children
}
