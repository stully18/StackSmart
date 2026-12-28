import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/lib/auth-token', () => ({
  getAccessToken: vi.fn().mockResolvedValue('tok'),
  getScreenUser: () => 'carol',
  assertTokenIsFor: () => {},
}));

import { deleteLoan, fetchLoans, loanToPayload, recordToLoan, saveLoan } from '@/lib/loans';
import { draftFromRecord, loanProblem, newDraft, optimizerProblem, saveState } from '@/lib/loan-drafts';
import type { Loan, LoanRecord } from '@/types';

const record: LoanRecord = {
  loan_id: '7f0c2c0e-6c0b-4a0e-9a53-0d9c4b0c0001', loan_type: 'credit_card', loan_name: 'Card', principal: 2000,
  interest_rate_percent: 18.5, minimum_payment: 50, term_months: null, sort_order: 3,
  created_at: '2026-12-28T00:00:00Z', updated_at: '2026-12-28T00:00:00Z',
};
const loan: Loan = recordToLoan(record);
const reply = (status: number, body: unknown) => ({ ok: status < 400, status, json: async () => body }) as Response;
const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

describe('loan conversion', () => {
  it('keeps the interest rate as a percentage in both directions', () => {
    expect(loan.interest_rate).toBe(18.5);
    expect(loan.term_months).toBeUndefined();
    expect(loanToPayload(loan, 3)).toEqual({
      loan_type: 'credit_card', loan_name: 'Card', principal: 2000, interest_rate_percent: 18.5,
      minimum_payment: 50, term_months: null, sort_order: 3,
    });
  });

  it('names a loan left blank', () => {
    expect(loanToPayload({ ...loan, loan_name: '  ' }, 0).loan_name).toBe('Untitled loan');
  });
});

describe('loan requests', () => {
  it('reads the list from the API', async () => {
    fetchMock.mockResolvedValue(reply(200, { loans: [record] }));
    expect(await fetchLoans()).toEqual([record]);
  });

  it('saves one loan under its own id and touches nothing else', async () => {
    fetchMock.mockResolvedValue(reply(200, record));
    await saveLoan(loan, 3);
    await saveLoan(loan, 3);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    for (const [url, init] of fetchMock.mock.calls) {
      expect(url).toBe(`https://api.example.test/api/loans/${record.loan_id}`);
      expect(init.method).toBe('PUT');
      expect(JSON.parse(init.body)).not.toHaveProperty('user_id');
    }
  });

  it('treats a loan that is already gone as removed, but reports other failures', async () => {
    fetchMock.mockResolvedValueOnce(reply(404, { detail: 'Loan not found' }));
    await expect(deleteLoan(record.loan_id)).resolves.toBeUndefined();
    fetchMock.mockResolvedValueOnce(reply(503, { detail: 'Try again' }));
    await expect(deleteLoan(record.loan_id)).rejects.toThrow('Try again');
  });
});

describe('save state', () => {
  const draft = draftFromRecord(record);

  it('moves between saved, unsaved, saving and error', () => {
    expect(saveState(draft)).toBe('saved');
    const edited = { ...draft, loan: { ...draft.loan, principal: 1999 } };
    expect(saveState(edited)).toBe('unsaved');
    expect(saveState({ ...edited, saving: true })).toBe('saving');
    expect(saveState({ ...edited, error: 'Failed' })).toBe('error');
  });

  it('is saved again when an edit is undone', () => {
    expect(saveState({ ...draft, loan: { ...draft.loan, principal: 2000 } })).toBe('saved');
  });

  it('starts a new loan as unsaved, after the highest existing position', () => {
    const added = newDraft('new-id', [draft]);
    expect(saveState(added)).toBe('unsaved');
    expect(added.sortOrder).toBe(4);
    expect(added.sentToServer).toBe(false);
  });

  it('catches values the API would refuse', () => {
    expect(loanProblem(loan)).toBeNull();
    expect(loanProblem({ ...loan, principal: -1 })).toMatch(/negative/);
    expect(loanProblem({ ...loan, interest_rate: 101 })).toMatch(/between 0 and 100/);
  });
});

describe('optimizerProblem', () => {
  it('accepts loans with a balance and a payment', () => {
    expect(optimizerProblem([loan])).toBeNull();
  });

  it('names the loan and what it is missing', () => {
    expect(optimizerProblem([loan, { ...loan, loan_name: 'Car', principal: 0 }])).toBe(
      'Car needs an amount owed above $0. Fill it in, or remove that loan.',
    );
    expect(optimizerProblem([{ ...loan, loan_name: ' ', principal: 0, minimum_payment: 0 }])).toBe(
      'Loan 1 needs an amount owed and a monthly payment above $0. Fill it in, or remove that loan.',
    );
  });

  it('explains the 50-loan limit', () => {
    expect(optimizerProblem(Array(50).fill(loan))).toBeNull();
    expect(optimizerProblem(Array(51).fill(loan))).toBe(
      'The optimizer can compare up to 50 loans at once. You have 51.',
    );
  });

  it('names a loan with an impossible number', () => {
    expect(optimizerProblem([{ ...loan, interest_rate: 101 }])).toBe('Card: Interest rate must be between 0 and 100.');
  });
});
