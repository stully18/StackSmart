import { describe, expect, it } from 'vitest';
import { axisTop, fillDays } from '@/lib/signups';
import { needsUsername, usernameProblem } from '@/lib/username';

describe('username rule', () => {
  it('accepts 3 to 20 letters, numbers and underscores', () => {
    for (const name of ['sam', 'Sam_1', 'a'.repeat(20)]) expect(usernameProblem(name)).toBeNull();
    for (const name of ['', 'ab', 'a'.repeat(21), 'sam smith', 'sam-1', 'sam@example.com']) expect(usernameProblem(name)).not.toBeNull();
  });

  it('asks for one inside the app but not on public or account pages', () => {
    expect(['/tools', '/plans', '/settings', '/admin'].every(needsUsername)).toBe(true);
    expect(['/', '/privacy', '/terms', '/auth/username'].some(needsUsername)).toBe(false);
  });
});

describe('sign-up chart data', () => {
  it('fills the days without sign-ups and ends today', () => {
    const days = fillDays([{ date: '2026-12-27', count: 4 }], 3, new Date('2026-12-28T23:30:00Z'));
    expect(days).toEqual([{ date: '2026-12-26', count: 0 }, { date: '2026-12-27', count: 4 }, { date: '2026-12-28', count: 0 }]);
  });

  it('picks an even axis top at or above the highest day', () => {
    expect([0, 1, 3, 5, 7, 12, 45, 130].map(axisTop)).toEqual([2, 2, 4, 6, 8, 20, 50, 200]);
  });
});
