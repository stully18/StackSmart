import type { ReactNode } from 'react'

export type Message = { type: 'success' | 'error'; text: string } | null

export function SettingsCard({ title, description, message, danger = false, children }: {
  title: string
  description?: ReactNode
  message?: Message
  danger?: boolean
  children: ReactNode
}) {
  return (
    <section className={`bg-surface border rounded-xl p-6 sm:p-8 ${danger ? 'border-destructive/40' : 'border-border-subtle'}`}>
      <h2 className="text-2xl font-semibold tracking-tight text-text-primary">{title}</h2>
      {description && <p className="mt-2 text-sm text-text-secondary">{description}</p>}
      <div className="mt-6">
        {message && (
          <div role={message.type === 'error' ? 'alert' : 'status'}
            className={`mb-4 p-4 rounded-lg border-l-4 bg-surface-elevated/40 text-sm ${message.type === 'success' ? 'border-success text-success' : 'border-destructive text-red-400'}`}>
            {message.text}
          </div>
        )}
        {children}
      </div>
    </section>
  )
}
