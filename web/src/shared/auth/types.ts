/**
 * Shared auth types. Imported from both server (session/dal) and client
 * (AuthProvider) contexts, so this file must NOT import 'server-only'.
 *
 * `SessionUser` is defined in `auth.config.ts` (the per-project file) and
 * re-exported here as the stable import surface for the rest of the app.
 */
export type {SessionUser} from './auth.config';

export type {SessionData} from './session';
