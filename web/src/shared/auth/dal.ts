import 'server-only';

import {cache} from 'react';

import {getSession, type SessionData} from './session';
import type {SessionUser} from './auth.config';

/**
 * Returns the full iron-session record for the current request, or null if
 * the session cookie is absent / has no access token. Wrapped in React
 * `cache()` so repeated calls in the same RSC render deduplicate.
 */
export const getServerSession = cache(async (): Promise<SessionData | null> => {
    const session = await getSession();
    if (!session.accessToken) return null;
    return session;
});

/**
 * Convenience accessor — returns only the user object from the session.
 */
export const getCurrentUser = cache(async (): Promise<SessionUser | null> => {
    const session = await getServerSession();
    return session?.user ?? null;
});
