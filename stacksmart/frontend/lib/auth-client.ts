'use client'

import { createAuthClient } from '@neon/auth/next'

// Talks only to this site's /api/auth proxy, never to Neon directly.
export const authClient = createAuthClient()
