'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState, ReactNode } from 'react';
import { fetchProfile, putProfile } from '@/lib/api';
import type { FinancialProfile } from '@/types';
import { useAuth } from './AuthContext';

interface FinancialContextType {
  /** The saved profile, or null while loading, signed out, or after a failed load. */
  profile: FinancialProfile | null;
  isLoading: boolean;
  loadError: string | null;
  reload: () => Promise<void>;
  /** Save these fields and keep the rest as they are on the server. */
  saveProfile: (changes: Partial<FinancialProfile>) => Promise<FinancialProfile>;
}

const FinancialContext = createContext<FinancialContextType | undefined>(undefined);

export function FinancialProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const userId = user?.id ?? null;
  const currentUser = useRef(userId);
  currentUser.current = userId;
  const [profile, setProfile] = useState<FinancialProfile | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    if (!userId) return;
    setIsLoading(true);
    setLoadError(null);
    try {
      const next = await fetchProfile(userId);
      if (currentUser.current === userId) setProfile(next);
    } catch (error) {
      if (currentUser.current === userId) {
        setLoadError(error instanceof Error ? error.message : 'Unable to load your profile.');
      }
    } finally {
      if (currentUser.current === userId) setIsLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    setProfile(null);
    setLoadError(null);
    setIsLoading(false);
    // Earlier versions kept these numbers in the browser. They now live in the account.
    try {
      localStorage.removeItem('financialData');
    } catch {
      // Storage can be blocked; there is nothing to clean up then.
    }
    void reload();
  }, [reload]);

  const saveProfile = useCallback(async (changes: Partial<FinancialProfile>) => {
    // The API replaces the whole profile, so start from what is stored now
    // rather than from a copy that another tab may have changed.
    // Both steps name the user, so a switch in between stops the save.
    if (!userId) throw new Error('Please sign in to save this.');
    const latest = await fetchProfile(userId);
    const next = await putProfile({ ...latest, ...changes }, userId);
    if (currentUser.current === userId) {
      setProfile(next);
      setLoadError(null);
    }
    return next;
  }, [userId]);

  return (
    <FinancialContext.Provider value={{ profile, isLoading, loadError, reload, saveProfile }}>
      {children}
    </FinancialContext.Provider>
  );
}

export function useFinancialData() {
  const context = useContext(FinancialContext);
  if (!context) {
    throw new Error('useFinancialData must be used within a FinancialProvider');
  }
  return context;
}
