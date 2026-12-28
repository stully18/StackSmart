// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const { client, router } = vi.hoisted(() => ({
  client: { getSession: vi.fn(), token: vi.fn(), listAccounts: vi.fn(), signOut: vi.fn() },
  router: { push: vi.fn(), replace: vi.fn() },
}));
vi.mock('@/lib/auth-client', () => ({ authClient: client }));
vi.mock('next/navigation', () => ({ useRouter: () => router, usePathname: () => '/tools' }));

import { AuthProvider } from '@/app/context/AuthContext';
import { FinancialProvider } from '@/app/context/FinancialContext';
import DebtOptimizerPage from '@/app/tools/debt-optimizer/page';
import InvestmentPlanPage from '@/app/tools/investment-plan/page';
import MyPlansPage from '@/app/plans/page';
import { clearAccessToken } from '@/lib/auth-token';

// A small stand-in for the API. The token decides whose data is used, as on the server.
let signedIn = 'carol';
let budgets: Record<string, number | null>;
let holdProfile: Promise<void> | null;
const profileOf = (id: string) => ({ monthly_budget: budgets[id], current_savings: null, has_emergency_fund: null, risk_level: null, goal_code: null, time_horizon_years: null });
const savedPlan = { plan_id: 'p1', created_at: '2026-12-01T00:00:00Z', monthly_amount: 321, risk_level: 'moderate', goal_text: 'Carol goal', ai_model: null, allocations: [] };

const api = vi.fn(async (url: string, init: RequestInit = {}) => {
  const path = new URL(url).pathname;
  const auth = (init.headers as Record<string, string> | undefined)?.Authorization;
  const id = auth ? JSON.parse(atob(auth.split('.')[1])).sub : null;
  const reply = (body: unknown) => ({ ok: true, status: 200, json: async () => body }) as Response;
  if (path === '/api/me') return reply({ user_id: id, username: id, is_admin: false });
  if (path === '/api/profile') {
    if (init.method === 'PUT') budgets[id] = JSON.parse(String(init.body)).monthly_budget;
    else if (holdProfile) await holdProfile;
    return reply(profileOf(id));
  }
  if (path === '/api/loans') return reply({ loans: [] });
  if (path === '/api/plans') return reply({ plans: id === 'carol' ? [savedPlan] : [] });
  if (path === '/api/plan/generate') {
    return reply({ reasoning: [], target_allocation: [], satellite_stock_ideas: [], plan_source: 'baseline',
      advisor_summary: 'Summary for Carol', savings_recommendation: null, projection: null });
  }
  return { ok: false, status: 404, json: async () => ({}) } as Response;
});

let root: Root;
let host: HTMLElement;
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const show = async (page: React.ReactNode) => {
  await act(async () => root.render(<AuthProvider><FinancialProvider>{page}</FinancialProvider></AuthProvider>));
  await wait(50);
};
const switchTo = (id: string) => { signedIn = id; };
/** This tab comes back into view, which makes it read the session again. */
const lookAtTab = async () => {
  await act(async () => { document.dispatchEvent(new Event('visibilitychange')); });
  await wait(50);
};
const type = async (input: HTMLInputElement | HTMLTextAreaElement, value: string) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), 'value')!.set!.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
});
const budgetInput = () => host.querySelector<HTMLInputElement>('#debt-monthly-budget')!;

beforeEach(() => {
  vi.useFakeTimers({ now: new Date('2026-12-28T12:00:00Z') });
  (globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;
  signedIn = 'carol';
  budgets = { carol: 100, dave: 40 };
  holdProfile = null;
  clearAccessToken();
  client.getSession.mockImplementation(async () => ({ data: { user: { id: signedIn, email: `${signedIn}@example.com`, name: signedIn } }, error: null }));
  client.token.mockImplementation(async () => ({
    data: { token: `x.${btoa(JSON.stringify({ sub: signedIn, exp: Date.now() / 1000 + 900 }))}.y` }, error: null,
  }));
  vi.stubGlobal('fetch', api);
  host = document.body.appendChild(document.createElement('div'));
  root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('saves a typed budget to the account it was typed in', async () => {
  await show(<DebtOptimizerPage />);
  await type(budgetInput(), '777');
  await wait(1500);
  expect(budgets).toEqual({ carol: 777, dave: 40 });
});

it('cancels a waiting budget save when the account changes', async () => {
  await show(<DebtOptimizerPage />);
  await type(budgetInput(), '777');
  switchTo('dave');
  await lookAtTab();
  await wait(5000);
  expect(budgets).toEqual({ carol: 100, dave: 40 });
  expect(budgetInput().value).toBe('40');
});

it('stops a save that is halfway through when the account changes', async () => {
  await show(<DebtOptimizerPage />);
  let release = () => {};
  holdProfile = new Promise((resolve) => { release = resolve; });
  await type(budgetInput(), '777');
  await wait(1100); // the save has asked for the latest profile and is waiting
  switchTo('dave');
  await lookAtTab();
  release();
  await wait(5000);
  expect(budgets).toEqual({ carol: 100, dave: 40 });
});

it('shows the new account when a save finds the sign-in has changed', async () => {
  await show(<DebtOptimizerPage />);
  switchTo('dave');
  await wait(16 * 60_000); // the token kept in memory runs out
  await type(budgetInput(), '777');
  await wait(3000);
  expect(budgets).toEqual({ carol: 100, dave: 40 });
  expect(budgetInput().value).toBe('40');
});

it('clears a generated plan and its inputs', async () => {
  await show(<InvestmentPlanPage />);
  await type(host.querySelector<HTMLInputElement>('input[type=number], input[inputmode=decimal]')!, '250');
  await act(async () => host.querySelectorAll<HTMLInputElement>('input[type=radio]')[1].click());
  await act(async () => host.querySelector('form')!.requestSubmit());
  await wait(50);
  expect(host.textContent).toContain('Summary for Carol');
  switchTo('dave');
  await lookAtTab();
  expect(host.textContent).not.toContain('Summary for Carol');
  expect(Array.from(host.querySelectorAll('input')).some((input) => input.value === '250')).toBe(false);
});

it('replaces the list on My plans', async () => {
  await show(<MyPlansPage />);
  expect(host.textContent).toContain('Carol goal');
  switchTo('dave');
  await lookAtTab();
  expect(host.textContent).not.toContain('Carol goal');
  expect(host.textContent).toContain('No plans yet');
});
