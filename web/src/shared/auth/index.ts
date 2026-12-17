// Barrel for the importable core. The BFF route handlers (routes/), the
// middleware (proxy.example.ts) and the client integration glue
// (integration.example.ts) are copy-in templates, NOT exported here.

export {authConfig} from './auth.config';
export type {AuthConfig, AuthPaths, SessionUser} from './auth.config';

export {clearPendingMfa, getSession, sealPendingMfa, sealSession, sessionOptions} from './session';
export type {SessionData} from './session';

export {isMfaChallenge, isTokenPair} from './mfaChallenge';
export type {MfaChallengeBody, TokenPairBody} from './mfaChallenge';

export {getServerSession, getCurrentUser} from './dal';

export {performRefresh, REFRESH_WINDOW_MS, TRANSIENT_BACKOFF_MS} from './refresh';
export type {RefreshOutcome} from './refresh';

export {assertSameOrigin} from './csrf';

export {authedRequest} from './authedFetch';
export type {AuthedRequestOutcome} from './authedFetch';

export {resolveLoginLikeResponse} from './loginResponse';

export type {PublicKeyCredentialCreationJSON, PublicKeyCredentialRequestJSON} from './webauthn';

export {
    computeRefreshTiming,
    hasBroadcastChannelSupport,
    hasWebLocksSupport,
    RefreshCoordinator,
} from './refreshCoordinator';
export type {
    AccessTokenState,
    RefreshCoordinatorOptions,
    RefreshOutcome as CoordinatorRefreshOutcome,
    RefreshTiming,
} from './refreshCoordinator';

export {AuthProvider, useUser} from './AuthProvider';
