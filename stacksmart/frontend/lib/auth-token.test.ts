import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { token } = vi.hoisted(() => ({ token: vi.fn() }));
vi.mock('@/lib/auth-client', () => ({ authClient: { token } }));

import { clearAccessToken, getAccessToken, tokenExpiry } from '@/lib/auth-token';

const NOW = new Date('2026-12-28T12:00:00Z');
const jwt = (secondsLeft: number, id = 'a') =>
  `x.${btoa(JSON.stringify({ exp: NOW.getTime() / 1000 + secondsLeft, id }))}.y`;
const answer = (value: string) => ({ data: { token: value }, error: null });

beforeEach(() => {
  vi.useFakeTimers({ now: NOW });
  clearAccessToken();
  token.mockReset();
});
afterEach(() => vi.useRealTimers());

describe('getAccessToken', () => {
  it('reuses a token until a minute before it expires', async () => {
    token.mockResolvedValueOnce(answer(jwt(900))).mockResolvedValueOnce(answer(jwt(1800, 'b')));
    const first = await getAccessToken();
    vi.advanceTimersByTime(800_000);
    expect(await getAccessToken()).toBe(first);
    expect(token).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(50_000);
    expect(await getAccessToken()).not.toBe(first);
    expect(token).toHaveBeenCalledTimes(2);
  });

  it('asks once when several requests need a token together', async () => {
    token.mockResolvedValue(answer(jwt(900)));
    await Promise.all([getAccessToken(), getAccessToken(), getAccessToken()]);
    expect(token).toHaveBeenCalledTimes(1);
  });

  it('replaces the token when forced', async () => {
    token.mockResolvedValue(answer(jwt(900)));
    await getAccessToken();
    await getAccessToken({ forceRefresh: true });
    expect(token).toHaveBeenCalledTimes(2);
  });

  it('returns null when signed out but reports an outage as an error', async () => {
    token.mockRejectedValueOnce(Object.assign(new Error('Unauthorized'), { status: 401 }));
    expect(await getAccessToken()).toBeNull();
    token.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(getAccessToken()).rejects.toThrow('Unable to check your sign-in');
  });

  it('drops a token that arrives after the account changed', async () => {
    let finish: (value: unknown) => void = () => {};
    token.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const late = getAccessToken();
    clearAccessToken();
    finish(answer(jwt(900)));
    expect(await late).toBeNull();
    token.mockResolvedValueOnce(answer(jwt(900, 'next-user')));
    expect(await getAccessToken()).toBe(jwt(900, 'next-user'));
  });

  it('treats an unreadable token as already expired', () => {
    expect(tokenExpiry('not-a-jwt')).toBe(0);
  });
});
