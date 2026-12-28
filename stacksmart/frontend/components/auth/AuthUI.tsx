'use client'

import { useId, type InputHTMLAttributes, type ReactNode } from 'react'
import Link from 'next/link'
import { Layers } from 'lucide-react'

/** Shared frame and controls for the account pages, so they all look the same. */
export function AuthCard({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children: ReactNode }) {
  return (
    <div className="w-full max-w-md py-20 lg:py-8">
      <Link
        href="/"
        aria-label="Back to StackSmart home"
        className="absolute top-6 left-6 z-20 flex items-center gap-3 rounded-md group"
      >
        <Layers size={22} className="text-primary" aria-hidden />
        <span className="text-[1.35rem] font-semibold tracking-tight text-text-primary transition-colors group-hover:text-white">
          StackSmart
        </span>
      </Link>
      <div className="glass-card rounded-xl shadow-2xl shadow-black/60 p-6 sm:p-8">
        <div className="text-center mb-8">
          <h1 className="text-3xl font-semibold tracking-tight text-text-primary mb-2">{title}</h1>
          {subtitle && <p className="text-text-secondary">{subtitle}</p>}
        </div>
        {children}
      </div>
    </div>
  )
}

export function Notice({ kind, children }: { kind: 'error' | 'success' | 'info'; children: ReactNode }) {
  const tone = {
    error: 'border-destructive text-red-400',
    success: 'border-success text-success',
    info: 'border-primary text-text-secondary',
  }[kind]
  return (
    <div role={kind === 'error' ? 'alert' : 'status'} className={`mb-6 p-4 bg-surface border-l-4 rounded-lg text-sm font-medium ${tone}`}>
      {children}
    </div>
  )
}

export const inputClass =
  'w-full px-4 py-2 min-h-11 bg-surface-elevated/60 border border-border-subtle rounded-lg text-text-primary placeholder-text-muted focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary/20 transition-all disabled:opacity-60'

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  error?: string
  hint?: string
}

export function TextField({ label, error, hint, id, className = '', ...props }: TextFieldProps) {
  const generatedId = useId()
  const fieldId = id ?? generatedId
  const noteId = `${fieldId}-note`
  return (
    <div>
      <label htmlFor={fieldId} className="block text-sm font-medium text-text-secondary mb-2">
        {label}
      </label>
      <input
        {...props}
        id={fieldId}
        aria-invalid={error ? true : undefined}
        aria-describedby={error || hint ? noteId : undefined}
        className={`${inputClass} ${className}`}
      />
      {(error || hint) && (
        <p id={noteId} className={`text-sm mt-1 ${error ? 'text-red-400' : 'text-text-secondary'}`}>
          {error || hint}
        </p>
      )}
    </div>
  )
}

export function CodeField({ value, onChange, disabled }: { value: string; onChange: (code: string) => void; disabled?: boolean }) {
  return (
    <TextField
      label="6-digit code"
      id="code"
      value={value}
      onChange={(event) => onChange(event.target.value.replace(/\D/g, '').slice(0, 6))}
      inputMode="numeric"
      autoComplete="one-time-code"
      placeholder="123456"
      disabled={disabled}
      className="text-center text-xl tracking-[0.4em]"
    />
  )
}

export function SubmitButton({ busy, busyText, children }: { busy: boolean; busyText: string; children: ReactNode }) {
  return (
    <button
      type="submit"
      aria-busy={busy}
      disabled={busy}
      className="w-full min-h-11 px-4 py-2 btn-gradient text-gray-900 font-semibold rounded-lg disabled:bg-surface-elevated disabled:text-text-muted disabled:cursor-not-allowed disabled:bg-none"
    >
      {busy ? busyText : children}
    </button>
  )
}

export function GoogleButton({ busy, disabled, onClick }: { busy: boolean; disabled: boolean; onClick: () => void }) {
  return (
    <>
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-busy={busy}
        className="flex w-full min-h-11 items-center justify-center gap-3 rounded-lg border border-border bg-surface-elevated/60 px-4 py-2 font-medium text-text-primary hover:border-text-muted hover:bg-surface-elevated disabled:opacity-60"
      >
        <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden>
          <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.5 5.5 0 0 1-2.4 3.6v3H20c2.3-2.1 3.5-5.2 3.5-8.8z" />
          <path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.1 0-5.8-2.1-6.700-5H1.300v3.100A12 12 0 0 0 12 24z" />
          <path fill="#FBBC05" d="M5.300 14.300a7.200 7.200 0 0 1 0-4.600V6.600H1.300a12 12 0 0 0 0 10.800l4-3.100z" />
          <path fill="#EA4335" d="M12 4.800c1.800 0 3.300.6 4.600 1.800L20 3.100A12 12 0 0 0 1.300 6.600l4 3.100c.9-2.900 3.600-4.900 6.700-4.900z" />
        </svg>
        {busy ? 'Opening Google...' : 'Continue with Google'}
      </button>
      <div className="my-6 flex items-center gap-3 text-xs text-text-secondary" aria-hidden>
        <span className="h-px flex-1 bg-border" />
        or use your email
        <span className="h-px flex-1 bg-border" />
      </div>
    </>
  )
}

export const authLinkClass = 'text-primary hover:text-primary-hover font-semibold transition-colors'
