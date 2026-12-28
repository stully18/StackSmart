import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// Only the token itself is faked; the check on whose it is stays real.
const { getAccessToken } = vi.hoisted(() => ({ getAccessToken: vi.fn() }));
vi.mock('@/lib/auth-client', () => ({ authClient: {} }));
vi.mock('@/lib/auth-token', async (original) => ({ ...(await original<typeof import('@/lib/auth-token')>()), getAccessToken }));

const tokenFor = (sub: string, mark = '') => `x${mark}.${btoa(JSON.stringify({ sub }))}.y`;

// NEXT_PUBLIC_API_URL is provided via vitest.config.ts `test.env` so that
// lib/api.ts (which reads it at import time) does not throw on import.

import {
  ApiError,
  apiFetch,
  fetchPlanGenerationStatus,
  logAppEvent,
  putProfile,
  generatePersonalizedPlan,
  getApiErrorMessage,
  deleteAccount,
} from '@/lib/api';
import { AccountMismatchError, onAccountMismatch, setScreenUser } from '@/lib/auth-token';

// ---- Minimal Response stub that lets us control `.ok` and `.json()` ----------
function makeResponse(opts: {
  ok: boolean;
  status: number;
  body: unknown;
}): Response {
  return {
    ok: opts.ok,
    status: opts.status,
    json: async () => opts.body,
  } as unknown as Response;
}

beforeEach(() => {
  getAccessToken.mockReset();
  getAccessToken.mockResolvedValue(tokenFor('carol'));
  setScreenUser('carol');
});

describe('getApiErrorMessage', () => {
  it('prefers a string `detail` field', async () => {
    const res = makeResponse({
      ok: false,
      status: 429,
      body: { detail: 'You already generated an AI plan today.' },
    });
    expect(await getApiErrorMessage(res, 'fallback')).toBe(
      'You already generated an AI plan today.'
    );
  });

  it('prefers a string `message` field when no `detail`', async () => {
    const res = makeResponse({
      ok: false,
      status: 400,
      body: { message: 'bad input' },
    });
    expect(await getApiErrorMessage(res, 'fallback')).toBe('bad input');
  });

  it('falls back for 5xx', async () => {
    const res = makeResponse({ ok: false, status: 500, body: {} });
    expect(await getApiErrorMessage(res)).toMatch(/having trouble/);
  });

  it('falls back for 404', async () => {
    const res = makeResponse({ ok: false, status: 404, body: {} });
    expect(await getApiErrorMessage(res, 'my fallback')).toBe("That StackSmart API route was not found. Please refresh and try again.");
  });

  it('uses the supplied fallback for other client errors', async () => {
    const res = makeResponse({ ok: false, status: 403, body: {} });
    expect(await getApiErrorMessage(res, 'my fallback')).toBe('my fallback');
  });
});

describe('fetchPlanGenerationStatus', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it('GETs the status endpoint with a bearer token and returns the body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      makeResponse({
        ok: true,
        status: 200,
        body: { limit: 10, used_count: 0, remaining: 10, used_today: false, generation: null },
      })
    );
    vi.stubGlobal('fetch', fetchMock);

    const result = await fetchPlanGenerationStatus();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('https://api.example.test/api/plan/generate/status');
    expect(init.headers.Authorization).toBe(`Bearer ${tokenFor('carol')}`);
    expect(init.method ?? 'GET').toBe('GET');
    expect(result).toEqual({ limit: 10, used_count: 0, remaining: 10, used_today: false, generation: null });
  });

  it('throws an Error including the API detail on non-ok response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      makeResponse({
        ok: false,
        status: 429,
        body: { detail: 'You already generated an AI plan today.' },
      })
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(fetchPlanGenerationStatus()).rejects.toThrow(
      /already generated an AI plan today/i
    );
  });
});

describe('generatePersonalizedPlan', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  it('POSTs the payload with JSON + bearer headers and returns the body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      makeResponse({ ok: true, status: 200, body: { portfolio_name: 'Plan' } })
    );
    vi.stubGlobal('fetch', fetchMock);

    const payload = { monthly_investment_amount: 500 };
    const result = await generatePersonalizedPlan(payload);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('https://api.example.test/api/plan/generate');
    expect(init.method).toBe('POST');
    expect(init.headers['Content-Type']).toBe('application/json');
    expect(init.headers.Authorization).toBe(`Bearer ${tokenFor('carol')}`);
    expect(init.body).toBe(JSON.stringify(payload));
    expect(result).toEqual({ portfolio_name: 'Plan' });
  });

  it('throws on non-ok response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      makeResponse({
        ok: false,
        status: 500,
        body: { detail: 'AI plan generation is unavailable right now.' },
      })
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(generatePersonalizedPlan({})).rejects.toThrow(
      /unavailable right now/i
    );
  });

  it('round-trips the rich advisor dashboard payload unchanged', async () => {
    const richBody = {
      portfolio_name: 'AI Goal-Based Growth Plan',
      risk_profile: 'Aggressive, goal-aware',
      target_allocation: [],
      monthly_investment_breakdown: {},
      projected_value_1yr: 12000,
      projected_value_5yr: 80000,
      projected_value_10yr: 210000,
      projected_value_20yr: 800000,
      projected_value_30yr: 1800000,
      expected_annual_return: 8.1,
      portfolio_expense_ratio: 0.05,
      rebalancing_frequency: 'Quarterly',
      reasoning: ['Goal and risk tolerance support growth tilt.'],
      next_steps: ['Automate monthly investing.'],
      warnings: ['Educational guidance only.'],
      advisor_summary: 'Prioritize investing while keeping liquidity safe.',
      advisor_cards: [
        {
          title: 'Investing Priority',
          priority: 1,
          category: 'investing',
          recommendation: 'Invest most of the monthly surplus into diversified ETFs.',
          rationale: 'The user selected aggressive risk and income generation.',
          action_items: ['Set up recurring contributions.'],
          monthly_amount: 800,
          confidence: 'high',
        },
        {
          title: 'Satellite Idea',
          priority: 2,
          category: 'satellite_stock',
          recommendation: 'Small optional satellite pick.',
          rationale: 'Optional tilt.',
          action_items: [],
          confidence: 'low',
        },
      ],
      monthly_action_plan: {
        available_monthly_amount: 1000,
        etf_investing_amount: 800,
        debt_extra_payment_amount: 100,
        emergency_fund_amount: 100,
        notes: ['Only shown because income/expense context exists.'],
      },
      satellite_stock_ideas: [
        {
          ticker: 'AAPL',
          name: 'Apple Inc.',
          allocation_percent: 3,
          monthly_amount: 30,
          reason: 'Optional satellite exposure, not core allocation.',
          risk_note: 'Single-stock risk; cap total satellite exposure.',
        },
      ],
      advisor_assumptions: {
        confidence: 'medium',
        data_used: ['loans', 'income', 'goal', 'emergency fund'],
        missing_data: ['tax filing status'],
        caveats: ['No professional advice.'],
      },
      plan_source: 'ai',
    };

    const fetchMock = vi.fn().mockResolvedValue(
      makeResponse({ ok: true, status: 200, body: richBody })
    );
    vi.stubGlobal('fetch', fetchMock);

    const result = await generatePersonalizedPlan(
      { monthly_investment_amount: 1000 }
    );

    // generatePersonalizedPlan returns the parsed JSON verbatim, so rich
    // advisor fields must survive the round-trip untouched.
    expect(result).toEqual(richBody);
    expect(result.advisor_summary).toBe('Prioritize investing while keeping liquidity safe.');
    expect(result.advisor_cards).toHaveLength(2);
    expect(result.advisor_cards[0]).toMatchObject({
      priority: 1,
      category: 'investing',
      monthly_amount: 800,
      confidence: 'high',
    });
    expect(result.monthly_action_plan.etf_investing_amount).toBe(800);
    expect(result.satellite_stock_ideas[0]).toMatchObject({
      ticker: 'AAPL',
      allocation_percent: 3,
      risk_note: 'Single-stock risk; cap total satellite exposure.',
    });
    expect(result.advisor_assumptions).toMatchObject({
      confidence: 'medium',
      data_used: ['loans', 'income', 'goal', 'emergency fund'],
      missing_data: ['tax filing status'],
    });
    expect(result.plan_source).toBe('ai');
  });
});


describe('planning network errors', () => {
  it('explains connection failures instead of showing Failed to fetch', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(generatePersonalizedPlan({})).rejects.toThrow('Unable to connect to StackSmart');
  });

  it('explains timeouts without implying that a plan was generated', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('Timed out', 'TimeoutError')));
    await expect(generatePersonalizedPlan({})).rejects.toThrow('Plan generation took too long');
  });
});

describe('apiFetch', () => {
  const unauthorized = () => makeResponse({ ok: false, status: 401, body: { detail: 'Invalid token' } });
  const ok = (body: unknown) => makeResponse({ ok: true, status: 200, body });

  it('gets one new token after a 401 and repeats the same request', async () => {
    getAccessToken.mockResolvedValueOnce(tokenFor('carol', 'old')).mockResolvedValueOnce(tokenFor('carol', 'new'));
    const fetchMock = vi.fn().mockResolvedValueOnce(unauthorized()).mockResolvedValueOnce(ok({ done: true }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(apiFetch('/api/thing', { method: 'PUT', body: { a: 1 } })).resolves.toEqual({ done: true });

    expect(getAccessToken).toHaveBeenNthCalledWith(2, { forceRefresh: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls.map(([, init]) => init.headers.Authorization)).toEqual([
      `Bearer ${tokenFor('carol', 'old')}`,
      `Bearer ${tokenFor('carol', 'new')}`,
    ]);
    expect(fetchMock.mock.calls[1][1].body).toBe('{"a":1}');
  });

  it('gives up after one retry', async () => {
    const fetchMock = vi.fn().mockResolvedValue(unauthorized());
    vi.stubGlobal('fetch', fetchMock);
    await expect(apiFetch('/api/thing')).rejects.toMatchObject({ status: 401, message: expect.stringContaining('sign in again') });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('does not call the API when nobody is signed in', async () => {
    getAccessToken.mockResolvedValue(null);
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    await expect(apiFetch('/api/thing')).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('keeps the status of other errors and does not retry them', async () => {
    const fetchMock = vi.fn().mockResolvedValue(makeResponse({ ok: false, status: 409, body: { detail: 'Taken' } }));
    vi.stubGlobal('fetch', fetchMock);
    await expect(apiFetch('/api/thing')).rejects.toMatchObject({ status: 409, message: 'Taken' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('never lets a failed usage event reach the caller, and sends only its type', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('offline'));
    vi.stubGlobal('fetch', fetchMock);
    await expect(logAppEvent('sign_in')).resolves.toBeUndefined();
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ event_type: 'sign_in' });
  });

  it('sends all six profile fields, with null for unanswered ones, and no server timestamp', async () => {
    const fetchMock = vi.fn().mockResolvedValue(ok({}));
    vi.stubGlobal('fetch', fetchMock);
    const profile = { monthly_budget: 5, current_savings: null, has_emergency_fund: false, risk_level: null, goal_code: null, time_horizon_years: 10 };
    await putProfile({ ...profile, updated_at: '2026-01-01' });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual(profile);
  });
});

describe('when another tab has switched accounts', () => {
  const reload = vi.fn();
  const fetchMock = vi.fn();
  let stop = () => {};
  beforeEach(() => {
    reload.mockReset();
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
    stop = onAccountMismatch(reload);
  });
  afterEach(() => stop());

  it('sends nothing and reloads the session', async () => {
    getAccessToken.mockResolvedValue(tokenFor('dave'));
    await expect(deleteAccount('carol')).rejects.toBeInstanceOf(AccountMismatchError);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('checks the token again before the retry after a 401', async () => {
    getAccessToken.mockResolvedValueOnce(tokenFor('carol')).mockResolvedValueOnce(tokenFor('dave'));
    fetchMock.mockResolvedValue(makeResponse({ ok: false, status: 401, body: {} }));
    await expect(apiFetch('/api/thing', { method: 'DELETE' })).rejects.toBeInstanceOf(AccountMismatchError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('sends nothing if the screen changes while the token is fetched', async () => {
    getAccessToken.mockImplementation(async () => {
      setScreenUser('dave');
      return tokenFor('dave');
    });
    await expect(putProfile({} as never)).rejects.toBeInstanceOf(AccountMismatchError);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('names the account to delete, and treats a 409 as a switched account', async () => {
    fetchMock.mockResolvedValue(makeResponse({ ok: false, status: 409, body: { detail: 'Other account' } }));
    await expect(deleteAccount('carol')).rejects.toBeInstanceOf(AccountMismatchError);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ user_id: 'carol' });
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
