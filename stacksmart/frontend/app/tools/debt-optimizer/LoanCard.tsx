'use client';

import { AlertCircle, CheckCircle2, Circle, Loader2 } from 'lucide-react';
import NumberInput from '@/components/ui/NumberInput';
import { saveState, type LoanDraft, type SaveState } from '@/lib/loan-drafts';
import type { Loan, LoanType } from '@/types';

const fieldClass =
  'w-full bg-surface border border-border-subtle rounded-lg px-3 py-2 text-text-primary focus:border-primary focus:ring-1 focus:ring-primary/20 transition-all';

const status: Record<SaveState, { text: string; tone: string; icon: React.ReactNode }> = {
  unsaved: { text: 'Not saved', tone: 'text-warning', icon: <Circle size={14} aria-hidden /> },
  saving: { text: 'Saving...', tone: 'text-text-secondary', icon: <Loader2 size={14} className="animate-spin" aria-hidden /> },
  saved: { text: 'Saved', tone: 'text-success', icon: <CheckCircle2 size={14} aria-hidden /> },
  error: { text: 'Not saved', tone: 'text-red-400', icon: <AlertCircle size={14} aria-hidden /> },
};

interface LoanCardProps {
  draft: LoanDraft;
  onChange: <K extends keyof Loan>(field: K, value: Loan[K]) => void;
  onSave: () => void;
  onRemove: () => void;
}

export default function LoanCard({ draft, onChange, onSave, onRemove }: LoanCardProps) {
  const { loan } = draft;
  const state = saveState(draft);
  const { text, tone, icon } = status[state];
  const label = loan.loan_name.trim() || 'this loan';

  return (
    <div className="bg-surface-elevated/30 border border-border-subtle rounded-xl p-4">
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div>
          <label htmlFor={`loan-${loan.id}-type`} className="block text-sm text-text-muted mb-1">Loan Type</label>
          <select
            id={`loan-${loan.id}-type`} aria-label="Loan type"
            value={loan.loan_type}
            onChange={(e) => onChange('loan_type', e.target.value as LoanType)}
            className={fieldClass}
          >
            <option value="student_loan">Student Loan</option>
            <option value="car_loan">Car Loan</option>
            <option value="credit_card">Credit Card</option>
            <option value="personal_loan">Personal Loan</option>
            <option value="other">Other</option>
          </select>
        </div>

        <div className="md:col-span-2">
          <label htmlFor={`loan-${loan.id}-name`} className="block text-sm text-text-muted mb-1">Loan Name</label>
          <input
            type="text"
            id={`loan-${loan.id}-name`} aria-label="Loan name"
            value={loan.loan_name}
            maxLength={120}
            onChange={(e) => onChange('loan_name', e.target.value)}
            className={fieldClass}
            placeholder="e.g., Chase Credit Card"
          />
        </div>

        <div>
          <label htmlFor={`loan-${loan.id}-principal`} className="block text-sm text-text-muted mb-1">Amount Owed ($)</label>
          <NumberInput
            step="0.01" min="0"
            id={`loan-${loan.id}-principal`} aria-label="Amount owed" stepperLabel="Amount owed" value={loan.principal || ''}
            onChange={(e) => onChange('principal', parseFloat(e.target.value) || 0)}
            className={fieldClass}
            placeholder="25000"
          />
        </div>

        <div>
          <label htmlFor={`loan-${loan.id}-interest`} className="block text-sm text-text-muted mb-1">Interest Rate (%)</label>
          <NumberInput
            step="0.1" min="0" max="100"
            id={`loan-${loan.id}-interest`} aria-label="Interest rate" stepperLabel="Interest rate" value={loan.interest_rate || ''}
            onChange={(e) => onChange('interest_rate', parseFloat(e.target.value) || 0)}
            className={fieldClass}
            placeholder="7.5"
          />
        </div>

        <div>
          <label htmlFor={`loan-${loan.id}-payment`} className="block text-sm text-text-muted mb-1">Monthly Payment ($)</label>
          <NumberInput
            step="0.01" min="0"
            id={`loan-${loan.id}-payment`} aria-label="Monthly payment" stepperLabel="Monthly payment" value={loan.minimum_payment || ''}
            onChange={(e) => onChange('minimum_payment', parseFloat(e.target.value) || 0)}
            className={fieldClass}
            placeholder="200"
          />
        </div>
      </div>

      <div className="mt-4 flex flex-col gap-3 border-t border-border-subtle pt-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0 text-sm">
          <p role="status" className={`flex items-center gap-1.5 font-medium ${tone}`}>
            {icon}
            {text}
          </p>
          {draft.error && <p role="alert" className="mt-1 text-red-400">{draft.error}</p>}
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={onRemove}
            disabled={draft.saving}
            aria-label={`Remove ${label}`}
            className="flex-1 sm:flex-none min-h-11 px-4 py-2 bg-surface-elevated hover:bg-destructive/20 border border-border hover:border-destructive/50 text-text-secondary hover:text-red-400 text-sm rounded-lg disabled:opacity-50"
          >
            Remove
          </button>
          <button
            type="button"
            onClick={onSave}
            disabled={state === 'saving' || state === 'saved'}
            aria-busy={state === 'saving'}
            aria-label={`${state === 'error' ? 'Try saving again:' : 'Save'} ${label}`}
            className="flex-1 sm:flex-none min-h-11 min-w-28 px-4 py-2 bg-primary hover:bg-primary-hover text-[#0f2a00] text-sm font-semibold rounded-lg disabled:bg-surface-elevated disabled:text-text-secondary"
          >
            {state === 'error' ? 'Try again' : state === 'saving' ? 'Saving...' : 'Save'}
          </button>
        </div>
      </div>
    </div>
  );
}
