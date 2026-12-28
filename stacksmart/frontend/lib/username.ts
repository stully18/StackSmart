export const USERNAME_HINT = '3 to 20 letters, numbers or underscores'

/** Same rule as the database, checked early so the user hears about it sooner. */
export function usernameProblem(username: string): string | null {
  return /^[A-Za-z0-9_]{3,20}$/.test(username) ? null : `Use ${USERNAME_HINT}.`
}

/** True inside the app. Public pages and the account pages work without a username. */
export function needsUsername(pathname: string): boolean {
  return !['/', '/privacy', '/terms'].includes(pathname) && !pathname.startsWith('/auth')
}
