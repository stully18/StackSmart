import type {
  AccountInfo,
  AdminStats,
  AppEventType,
  FinancialProfile,
  FeedbackReaction,
  OptimizationRequest,
  OptimizationResult,
  PersonalizedPlanGenerationStatus,
  SavedPlan,
} from '@/types';
import { accountMismatch, assertTokenIsFor, getAccessToken, getScreenUser } from './auth-token';

const configuredApiBaseUrl = process.env.NEXT_PUBLIC_API_URL;
if (!configuredApiBaseUrl) {
  throw new Error('NEXT_PUBLIC_API_URL environment variable is not set');
}

const API_BASE_URL = configuredApiBaseUrl;
const DEFAULT_TIMEOUT_MS = 30_000;
const PLAN_TIMEOUT_MS = 120_000;

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    // The TypeScript target is ES5, which otherwise loses the subclass.
    Object.setPrototypeOf(this, ApiError.prototype);
    this.name = 'ApiError';
    this.status = status;
  }
}

export async function getApiErrorMessage(
  response: Response,
  fallback = 'Something went wrong. Please try again.'
): Promise<string> {
  try {
    const data = await response.json();
    if (typeof data?.detail === 'string') return data.detail;
    if (typeof data?.message === 'string') return data.message;
  } catch {
    // Some platform errors return plain text or an empty body.
  }

  if (response.status >= 500) {
    return 'The StackSmart API is having trouble right now. Please try again in a few minutes.';
  }

  if (response.status === 404) {
    return 'That StackSmart API route was not found. Please refresh and try again.';
  }

  return fallback;
}

export async function optimizeFinancialPath(
  request: OptimizationRequest
): Promise<OptimizationResult> {
  const response = await fetch(`${API_BASE_URL}/api/optimize`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(request),
  });

  if (!response.ok) {
    throw new Error(await getApiErrorMessage(response, 'Failed to optimize financial path'));
  }

  return response.json();
}

interface ApiFetchOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: unknown;
  fallback?: string;
  timeoutMs?: number;
  timeoutMessage?: string;
  /** Let the request finish even if the page is closed or changed. */
  keepalive?: boolean;
  /** Whose request this is. Defaults to the user on screen when it starts. */
  userId?: string | null;
}

/**
 * Call a signed-in API route. Sends a current token, and if the API rejects it,
 * fetches one new token and tries once more. A 401 means the request was not
 * carried out, so the retry is safe for every method. Nothing is sent when the
 * browser is now signed in as someone other than the user on screen.
 */
export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const {
    method = 'GET',
    body,
    fallback,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    timeoutMessage = 'That took too long. Please try again shortly.',
    keepalive,
    userId = getScreenUser(),
  } = options;

  const send = async (token: string): Promise<Response> => {
    try {
      return await fetch(`${API_BASE_URL}${path}`, {
        method,
        headers: {
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
          Authorization: `Bearer ${token}`,
        },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
        signal: AbortSignal.timeout(timeoutMs),
        ...(keepalive ? { keepalive } : {}),
      });
    } catch (error) {
      if (error instanceof Error && (error.name === 'TimeoutError' || error.name === 'AbortError')) {
        throw new ApiError(timeoutMessage, 0);
      }
      throw new ApiError('Unable to connect to StackSmart. Check your connection and try again shortly.', 0);
    }
  };

  const sessionEnded = () => new ApiError('Your session has ended. Please sign in again.', 401);

  const token = await getAccessToken();
  if (!token) throw sessionEnded();
  assertTokenIsFor(token, userId);

  let response = await send(token);
  if (response.status === 401) {
    const fresh = await getAccessToken({ forceRefresh: true });
    if (!fresh) throw sessionEnded();
    assertTokenIsFor(fresh, userId);
    response = await send(fresh);
    if (response.status === 401) throw sessionEnded();
  }

  if (!response.ok) {
    throw new ApiError(await getApiErrorMessage(response, fallback), response.status);
  }

  return response.json();
}

// ---- Account ----

export const fetchMe = () => apiFetch<AccountInfo>('/api/me');

export const saveUsername = (username: string) =>
  apiFetch<AccountInfo>('/api/me/username', { method: 'PUT', body: { username } });

/** Names the account on screen, so the API can refuse if the sign-in is for another one. */
export async function deleteAccount(userId: string): Promise<void> {
  try {
    await apiFetch('/api/me', {
      method: 'DELETE',
      body: { user_id: userId },
      userId,
      fallback: 'Your account was not deleted. Please try again.',
    });
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) throw accountMismatch();
    throw error;
  }
}

// ---- Financial profile ----

export const fetchProfile = (userId?: string) => apiFetch<FinancialProfile>('/api/profile', { userId });

/** Replaces the whole profile. Always send all six fields; null means unanswered. */
export const putProfile = (profile: FinancialProfile, userId?: string) =>
  apiFetch<FinancialProfile>('/api/profile', {
    method: 'PUT',
    userId,
    body: {
      monthly_budget: profile.monthly_budget ?? null,
      current_savings: profile.current_savings ?? null,
      has_emergency_fund: profile.has_emergency_fund ?? null,
      risk_level: profile.risk_level ?? null,
      goal_code: profile.goal_code ?? null,
      time_horizon_years: profile.time_horizon_years ?? null,
    },
  });

// ---- Plans ----

const planTimeout = {
  timeoutMs: PLAN_TIMEOUT_MS,
  timeoutMessage: 'Plan generation took too long. Please try again shortly.',
};

export const fetchPlanGenerationStatus = () =>
  apiFetch<PersonalizedPlanGenerationStatus>('/api/plan/generate/status', {
    ...planTimeout,
    fallback: 'Unable to check AI plan usage.',
  });

export const generatePersonalizedPlan = <T = any>(payload: unknown) =>
  apiFetch<T>('/api/plan/generate', {
    ...planTimeout,
    method: 'POST',
    body: payload,
    fallback: 'Unable to generate a plan from those inputs. Please adjust the numbers and try again.',
  });

export const fetchPlans = async (): Promise<SavedPlan[]> =>
  (await apiFetch<{ plans: SavedPlan[] }>('/api/plans')).plans;

export const deletePlan = (planId: string) =>
  apiFetch<{ deleted: boolean }>(`/api/plans/${encodeURIComponent(planId)}`, { method: 'DELETE' });

// ---- Usage events, feedback and admin ----

/** Best effort: a usage event must never block or break what the user is doing. */
export async function logAppEvent(eventType: AppEventType): Promise<void> {
  try {
    await apiFetch('/api/events', { method: 'POST', body: { event_type: eventType }, timeoutMs: 5000, keepalive: true });
  } catch (error) {
    if (process.env.NODE_ENV === 'development') console.warn(`[events] ${eventType} was not recorded:`, error);
  }
}

export const sendFeedback = (source: string, reaction: FeedbackReaction) =>
  apiFetch<{ recorded: boolean }>('/api/feedback', { method: 'POST', body: { source, reaction } });

export const fetchAdminStats = () => apiFetch<AdminStats>('/api/admin/stats');
