import { NextResponse } from 'next/server'

// Intentionally a no-op. Sessions are HTTP-only cookies handled by the
// /api/auth proxy; AuthContext reads the session and each protected page waits
// for it before redirecting. Checking here as well would cause double redirects.
// The backend verifies a token on every request, which is the real protection.
export async function middleware() {
  return NextResponse.next()
}

export const config = {
  matcher: [
    // Apply to all routes except static files and images
    '/((?!_next/static|_next/image|favicon.ico).*)',
  ],
}
