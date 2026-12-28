// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { client } = vi.hoisted(() => ({
  client: {
    signUp: { email: vi.fn() },
    signIn: { email: vi.fn() },
    emailOtp: { requestPasswordReset: vi.fn(), resetPassword: vi.fn(), verifyEmail: vi.fn() },
    updateUser: vi.fn(),
    listAccounts: vi.fn(),
    unlinkAccount: vi.fn(),
    revokeOtherSessions: vi.fn(),
    token: vi.fn(),
  },
}));
vi.mock('@/lib/auth-client', () => ({ authClient: client }));

import { finishSignUp, removeUnprovenPassword, startSignUp, updateName } from '@/lib/auth';
import { clearAccessToken, setScreenUser } from '@/lib/auth-token';

const ok = { data: {}, error: null };
const tokenFor = (sub: string) => ({ data: { token: `x.${btoa(JSON.stringify({ sub, exp: 9e9 }))}.y` }, error: null });
const accounts = (...ids: string[]) => ({ data: ids.map((providerId) => ({ providerId, id: `${providerId}-row`, accountId: 'other' })), error: null });

beforeEach(() => {
  vi.resetAllMocks();
  for (const call of [client.signUp.email, client.signIn.email, client.emailOtp.requestPasswordReset,
    client.emailOtp.resetPassword, client.updateUser, client.unlinkAccount, client.revokeOtherSessions]) {
    call.mockResolvedValue(ok);
  }
  client.token.mockResolvedValue(tokenFor('carol'));
  clearAccessToken();
  setScreenUser('carol');
});

describe('sign-up', () => {
  it('starts with a random password and always emails a code', async () => {
    await startSignUp({ email: 'a@example.com', name: 'A' });
    await startSignUp({ email: 'a@example.com', name: 'A' });
    const [first, second] = client.signUp.email.mock.calls.map(([input]) => input.password);
    expect(first).toMatch(/^[0-9a-f]{64}$/);
    expect(second).not.toBe(first);
    expect(client.emailOtp.requestPasswordReset).toHaveBeenCalledTimes(2);
  });

  it('sets the password with the code before signing in, and never only confirms the email', async () => {
    const input = { email: 'a@example.com', otp: '123456', password: 'mine-all-mine' };
    expect((await finishSignUp({ ...input, name: 'A' })).error).toBeNull();
    expect(client.emailOtp.resetPassword).toHaveBeenCalledWith(input);
    expect(client.emailOtp.resetPassword.mock.invocationCallOrder[0]).toBeLessThan(client.signIn.email.mock.invocationCallOrder[0]);
    expect(client.updateUser).toHaveBeenCalledWith({ name: 'A' });
    expect(client.emailOtp.verifyEmail).not.toHaveBeenCalled();
  });

  it('does not sign in when the code is wrong', async () => {
    client.emailOtp.resetPassword.mockResolvedValue({ data: null, error: { status: 400, message: 'Invalid OTP' } });
    const result = await finishSignUp({ email: 'a@example.com', otp: '000000', password: 'mine-all-mine', name: '' });
    expect(result.code).toBe('INVALID_OTP');
    expect(client.signIn.email).not.toHaveBeenCalled();
  });
});

describe('removeUnprovenPassword', () => {
  it('removes a password that sits beside Google, then ends other sessions', async () => {
    client.listAccounts.mockResolvedValue(accounts('credential', 'google'));
    await removeUnprovenPassword();
    expect(client.unlinkAccount).toHaveBeenCalledWith({ accountId: 'credential-row' });
    expect(client.revokeOtherSessions).toHaveBeenCalledTimes(1);
  });

  it.each([['a password only', ['credential']], ['Google only', ['google']]])('leaves %s alone', async (_name, ids) => {
    client.listAccounts.mockResolvedValue(accounts(...ids));
    await removeUnprovenPassword();
    expect(client.unlinkAccount).not.toHaveBeenCalled();
  });

  it('throws rather than let the account through when it cannot check or remove', async () => {
    client.listAccounts.mockRejectedValueOnce(new TypeError('offline'));
    await expect(removeUnprovenPassword()).rejects.toThrow();
    client.listAccounts.mockResolvedValue(accounts('credential', 'google'));
    client.unlinkAccount.mockRejectedValueOnce(new TypeError('offline'));
    await expect(removeUnprovenPassword()).rejects.toThrow();
  });
});

it('does not rename whoever another tab signed in', async () => {
  client.token.mockResolvedValue(tokenFor('dave'));
  expect((await updateName('Carol')).code).toBe('ACCOUNT_MISMATCH');
  expect(client.updateUser).not.toHaveBeenCalled();
});
