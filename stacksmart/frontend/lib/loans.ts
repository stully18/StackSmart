import type { Loan, LoanPayload, LoanRecord } from '@/types';
import { ApiError, apiFetch } from './api';

// `interest_rate_percent` holds the percentage the user typed (7.5 means 7.5%).
// It maps directly to `Loan.interest_rate`; the optimizer divides by 100 itself.
export function recordToLoan(record: LoanRecord): Loan {
  return {
    id: record.loan_id,
    loan_type: record.loan_type,
    loan_name: record.loan_name,
    principal: Number(record.principal),
    interest_rate: Number(record.interest_rate_percent),
    minimum_payment: Number(record.minimum_payment),
    term_months: record.term_months ?? undefined,
  };
}

export function loanToPayload(loan: Loan, sortOrder: number): LoanPayload {
  return {
    loan_type: loan.loan_type,
    loan_name: loan.loan_name.trim() || 'Untitled loan',
    principal: loan.principal,
    interest_rate_percent: loan.interest_rate,
    minimum_payment: loan.minimum_payment,
    term_months: loan.term_months ?? null,
    sort_order: sortOrder,
  };
}

/** The signed-in user's saved loans, in display order. */
export async function fetchLoans(): Promise<LoanRecord[]> {
  return (await apiFetch<{ loans: LoanRecord[] }>('/api/loans', { fallback: 'Unable to load your saved loans.' })).loans;
}

/**
 * Save one loan and leave the others alone. The browser chose the id, so sending
 * the same loan again updates it instead of making a second copy.
 */
export function saveLoan(loan: Loan, sortOrder: number): Promise<LoanRecord> {
  return apiFetch<LoanRecord>(`/api/loans/${encodeURIComponent(loan.id)}`, {
    method: 'PUT',
    body: loanToPayload(loan, sortOrder),
    fallback: 'This loan was not saved. Please check the numbers and try again.',
  });
}

/** Remove one loan. Already gone counts as removed. */
export async function deleteLoan(loanId: string): Promise<void> {
  try {
    await apiFetch(`/api/loans/${encodeURIComponent(loanId)}`, { method: 'DELETE' });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return;
    throw error;
  }
}
