'use client'

import { FormEvent, useState } from 'react'
import { CheckCircle2, MessageSquare, Send, XCircle } from 'lucide-react'
import { sendFeedback } from '@/lib/api'
import type { FeedbackReaction } from '@/types'

interface FeedbackPanelProps {
  source: string
}

// Written notes go to Formspark. Without an endpoint the panel asks for a reaction only.
const FORMSPARK_ENDPOINT = process.env.NEXT_PUBLIC_FORMSPARK_FEEDBACK_ENDPOINT

async function sendNote(source: string, reaction: FeedbackReaction, message: string) {
  const response = await fetch(FORMSPARK_ENDPOINT!, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({
      source,
      reaction,
      message,
      submitted_at: new Date().toISOString(),
      _email: { subject: `StackSmart beta feedback: ${source}` },
    }),
  })
  if (!response.ok) throw new Error(`Formspark returned ${response.status}`)
}

export default function FeedbackPanel({ source }: FeedbackPanelProps) {
  const [reaction, setReaction] = useState<FeedbackReaction>('useful')
  const [note, setNote] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [status, setStatus] = useState<'idle' | 'success' | 'error' | 'note-failed'>('idle')

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setIsSubmitting(true)
    const message = note.trim()
    try {
      // After a failed note, the reaction is already recorded: send only the note.
      if (status !== 'note-failed') await sendFeedback(source, reaction)
      if (FORMSPARK_ENDPOINT && message) {
        try {
          await sendNote(source, reaction, message)
        } catch (error) {
          console.error('[FeedbackPanel] Note was not sent:', error)
          setStatus('note-failed')
          return
        }
      }
      setNote('')
      setReaction('useful')
      setStatus('success')
    } catch (error) {
      console.error('[FeedbackPanel] Feedback submission failed:', error)
      setStatus('error')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="bg-surface border border-border-subtle rounded-xl p-5 sm:p-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="max-w-xl">
          <div className="mb-2 flex items-center gap-2 text-primary">
            <MessageSquare size={18} />
            <h3 className="text-lg font-semibold text-text-primary">Help shape the beta</h3>
          </div>
          <p className="text-sm leading-6 text-text-secondary">
            Tell us whether this result helped with the decision you were trying to make.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="grid w-full gap-3 lg:max-w-md">
          <select
            value={reaction}
            onChange={(event) => setReaction(event.target.value as FeedbackReaction)}
            className="w-full rounded-lg border border-border bg-surface-elevated/60 px-3 py-2 text-sm text-text-primary focus:border-primary focus:ring-1 focus:ring-primary/20"
            aria-label="Feedback reaction"
          >
            <option value="useful">Useful result</option>
            <option value="confusing">Confusing result</option>
            <option value="missing-context">Missing context</option>
            <option value="bug">Something broke</option>
          </select>
          {FORMSPARK_ENDPOINT && (
            <textarea
              aria-label="Your feedback (optional)"
              value={note}
              onChange={(event) => setNote(event.target.value)}
              rows={3}
              maxLength={2000}
              placeholder="Optional. Example: I was deciding whether to pay off a 7% loan or increase my 401(k)."
              className="w-full resize-none rounded-lg border border-border bg-surface-elevated/60 px-3 py-2 text-sm text-text-primary placeholder-text-muted/70 focus:border-primary focus:ring-1 focus:ring-primary/20"
            />
          )}
          <button
            type="submit"
            disabled={isSubmitting}
            aria-busy={isSubmitting}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-gray-900 transition-colors hover:bg-primary-hover active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Send size={16} />
            {isSubmitting ? 'Sending...' : 'Send Feedback'}
          </button>
          {status === 'success' && (
            <p role="status" className="flex items-center gap-2 text-xs font-medium text-primary">
              <CheckCircle2 size={14} />
              Feedback sent. Thanks for helping improve this beta.
            </p>
          )}
          {status === 'error' && (
            <p role="alert" className="flex items-center gap-2 text-xs font-medium text-red-400">
              <XCircle size={14} />
              Feedback did not send. Please try again in a minute.
            </p>
          )}
          {status === 'note-failed' && (
            <p role="alert" className="flex items-center gap-2 text-xs font-medium text-red-400">
              <XCircle size={14} />
              We saved your reaction, but your note did not send. Please try again.
            </p>
          )}
          {FORMSPARK_ENDPOINT && (
            <p className="text-xs text-text-secondary">
              Notes are not linked to your account. Leave out account numbers and other sensitive details.
            </p>
          )}
        </form>
      </div>
    </div>
  )
}
