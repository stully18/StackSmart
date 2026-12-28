'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import type { Loan } from '@/types';
import { deleteLoan, fetchLoans, saveLoan } from '@/lib/loans';
import { draftFromRecord, loanProblem, newDraft, saveState, type LoanDraft } from '@/lib/loan-drafts';

const messageFrom = (error: unknown, fallback: string) => (error instanceof Error ? error.message : fallback);

/** The loans on screen. Each one is saved, retried and removed on its own. */
export function useLoanDrafts(userId: string | null) {
  const [drafts, setDrafts] = useState<LoanDraft[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const currentUser = useRef(userId);
  currentUser.current = userId;

  const patch = useCallback((id: string, change: (draft: LoanDraft) => LoanDraft) => {
    setDrafts((current) => current.map((draft) => (draft.loan.id === id ? change(draft) : draft)));
  }, []);

  const load = useCallback(async () => {
    if (!userId) return;
    setIsLoading(true);
    setLoadError(null);
    try {
      const records = await fetchLoans();
      if (currentUser.current !== userId) return;
      // Keep anything typed while the saved loans were still loading.
      setDrafts((current) => {
        const loadedIds = new Set(records.map((record) => record.loan_id));
        return [...records.map(draftFromRecord), ...current.filter((draft) => !loadedIds.has(draft.loan.id))];
      });
    } catch (error) {
      if (currentUser.current === userId) setLoadError(messageFrom(error, 'Unable to load your saved loans.'));
    } finally {
      if (currentUser.current === userId) setIsLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    setDrafts([]);
    void load();
  }, [load]);

  const add = () => {
    const id = crypto.randomUUID();
    setDrafts((current) => [...current, newDraft(id, current)]);
  };

  const update = <K extends keyof Loan>(id: string, field: K, value: Loan[K]) =>
    patch(id, (draft) => ({ ...draft, loan: { ...draft.loan, [field]: value }, error: null }));

  const save = async (id: string) => {
    const draft = drafts.find((item) => item.loan.id === id);
    if (!draft || draft.saving) return;
    const problem = loanProblem(draft.loan);
    if (problem) {
      patch(id, (item) => ({ ...item, error: problem }));
      return;
    }
    const sent = draft.loan;
    patch(id, (item) => ({ ...item, saving: true, sentToServer: true, error: null }));
    try {
      const confirmed = draftFromRecord(await saveLoan(sent, draft.sortOrder));
      // Anything typed while saving stays on screen and shows as unsaved.
      patch(id, (item) => ({
        ...item,
        loan: item.loan === sent ? confirmed.loan : item.loan,
        saved: confirmed.loan,
        saving: false,
      }));
    } catch (error) {
      patch(id, (item) => ({ ...item, saving: false, error: messageFrom(error, 'This loan was not saved.') }));
    }
  };

  const remove = async (id: string) => {
    const index = drafts.findIndex((item) => item.loan.id === id);
    const draft = drafts[index];
    if (!draft || draft.saving) return;
    setDrafts((current) => current.filter((item) => item.loan.id !== id));
    if (!draft.sentToServer) return;
    try {
      await deleteLoan(id);
    } catch (error) {
      const failed = { ...draft, error: `Not removed. ${messageFrom(error, 'Please try again.')}` };
      setDrafts((current) => [...current.slice(0, index), failed, ...current.slice(index)]);
    }
  };

  // Ask before a reload or a closed tab throws away typed changes.
  const hasUnsaved = drafts.some((draft) => saveState(draft) !== 'saved');
  useEffect(() => {
    if (!hasUnsaved) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [hasUnsaved]);

  return { drafts, isLoading, loadError, reload: load, add, update, save, remove };
}
