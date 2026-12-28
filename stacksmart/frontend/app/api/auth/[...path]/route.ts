import { createNeonAuth } from '@neon/auth/next/server';

// Same-origin proxy to Neon Auth. Sessions live in HTTP-only cookies set here,
// so browser code never sees the session itself.
export const dynamic = 'force-dynamic';

type Handlers = ReturnType<ReturnType<typeof createNeonAuth>['handler']>;
type Method = keyof Handlers;

let handlers: Handlers | null = null;

// Created on first request, so a build does not need the auth settings.
function getHandlers(): Handlers {
  if (!handlers) {
    const baseUrl = process.env.NEON_AUTH_BASE_URL;
    const secret = process.env.NEON_AUTH_COOKIE_SECRET;
    if (!baseUrl || !secret) {
      throw new Error('NEON_AUTH_BASE_URL and NEON_AUTH_COOKIE_SECRET must be set');
    }
    handlers = createNeonAuth({ baseUrl, cookies: { secret } }).handler();
  }
  return handlers;
}

function forward(method: Method) {
  return async (request: Request, context: { params: { path: string[] } }) => {
    try {
      return await getHandlers()[method](request, { params: Promise.resolve(context.params) });
    } catch (error) {
      console.error('[auth proxy]', error instanceof Error ? error.message : error);
      return Response.json(
        { code: 'AUTH_UNAVAILABLE', message: 'Sign-in is unavailable right now. Please try again shortly.' },
        { status: 503 },
      );
    }
  };
}

export const GET = forward('GET');
export const POST = forward('POST');
export const PUT = forward('PUT');
export const PATCH = forward('PATCH');
export const DELETE = forward('DELETE');
