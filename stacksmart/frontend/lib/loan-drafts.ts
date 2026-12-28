import type { Loan, LoanRecord } from '@/types';
import { loanToPayload, recordToLoan } from './loans';

export type SaveState = 'unsaved' | 'saving' | 'saved' | 'error';

/** One loan card on screen: what is typed, and what the server last confirmed. */
export interface LoanDraft {
  loan: Loan;
  sortOrder: number;
  /** The last version the server confirmed, or null if it was never saved. */
  saved: Loan | null;
  /** A save was sent, so the server may hold this loan even if no reply came. */
  sentToServer: boolean;
  saving: boolean;
  error: string | null;
}

export function draftFromRecord(record: LoanRecord): LoanDraft {
  const loan = recordToLoan(record);
  return { loan, sortOrder: record.sort_order, saved: loan, sentToServer: true, saving: false, error: null };
}

export function newDraft(id: string, drafts: LoanDraft[]): LoanDraft {
  return {
    loan: {
      id,
      loan_type: 'student_loan',
      loan_name: `Loan ${drafts.length + 1}`,
      principal: 0,
      interest_rate: 0,
      minimum_payment: 0,
      term_months: 120,
    },
    sortOrder: drafts.reduce((highest, draft) => Math.max(highest, draft.sortOrder), -1) + 1,
    saved: null,
    sentToServer: false,
    saving: false,
    error: null,
  };
}

export function matchesSaved(draft: LoanDraft): boolean {
  return (
    draft.saved !== null &&
    JSON.stringify(loanToPayload(draft.loan, draft.sortOrder)) ===
      JSON.stringify(loanToPayload(draft.saved, draft.sortOrder))
  );
}

export function saveState(draft: LoanDraft): SaveState {
  if (draft.saving) return 'saving';
  if (draft.error) return 'error';
  return matchesSaved(draft) ? 'saved' : 'unsaved';
}

/** The API accepts at most this many loans in one calculation. */
const MAX_OPTIMIZER_LOANS = 50;

/** Names the first loan the optimizer cannot use, or null when all are ready. */
export function optimizerProblem(loans: Loan[]): string | null {
  if (loans.length > MAX_OPTIMIZER_LOANS) {
    return `The optimizer can compare up to ${MAX_OPTIMIZER_LOANS} loans at once. You have ${loans.length}.`;
  }
  for (let index = 0; index < loans.length; index += 1) {
    const loan = loans[index];
    const name = loan.loan_name.trim() || `Loan ${index + 1}`;
    const problem = loanProblem(loan);
    if (problem) return `${name}: ${problem}`;
    const missing = [
      loan.principal === 0 ? 'an amount owed' : null,
      loan.minimum_payment === 0 ? 'a monthly payment' : null,
    ].filter(Boolean);
    if (missing.length > 0) {
      return `${name} needs ${missing.join(' and ')} above $0. Fill it in, or remove that loan.`;
    }
  }
  return null;
}

/** A message when the loan cannot be saved as typed, otherwise null. */
export function loanProblem(loan: Loan): string | null {
  const amounts = [loan.principal, loan.minimum_payment];
  if (amounts.some((amount) => !Number.isFinite(amount) || amount < 0)) return 'Amounts cannot be negative.';
  if (!Number.isFinite(loan.interest_rate) || loan.interest_rate < 0 || loan.interest_rate > 100) {
    return 'Interest rate must be between 0 and 100.';
  }
  return null;
}
