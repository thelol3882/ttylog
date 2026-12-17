/**
 * Type-only documentation for the WebAuthn JSON this package's passkey
 * routes pass through verbatim. No runtime code, no dependency — these
 * interfaces exist so a consuming app's BROWSER-side code (which does NOT
 * live in this package — see below) can typecheck against the exact shape
 * the backend expects, instead of hand-rolling it. Getting this JSON
 * encoding wrong (raw `ArrayBuffer`s where a base64url string belongs, a
 * hand-rolled response shape, base64 instead of base64url) is the single
 * most common way a WebAuthn integration fails, and it fails silently at
 * the JSON.stringify boundary — `JSON.stringify(new ArrayBuffer(0))`
 * produces `"{}"`, not an error.
 *
 * ── What THIS PACKAGE does ──────────────────────────────────────────────
 * `routes/passkeys/*` proxy the options/credential JSON byte-for-byte
 * between the browser and the backend. It never inspects, decodes, or
 * reshapes the WebAuthn payloads — the backend's `py_webauthn` library
 * already produces/consumes the exact JSON the browser's WebAuthn API
 * expects (`WebAuthnOptionsOutputSerializer`'s docstring says as much), so
 * there is nothing for this layer to translate.
 *
 * ── What the CONSUMING APP must do (NOT this package) ───────────────────
 *
 * 1. Registration — adding a passkey to a signed-in user:
 *
 *    const options = await fetch('/api/auth/passkeys/registration/options', {
 *        method: 'POST',
 *    }).then((r) => r.json()); // PublicKeyCredentialCreationOptionsJSON
 *
 *    const cred = await navigator.credentials.create({
 *        // Decodes the base64url challenge/user.id/excludeCredentials[].id
 *        // for you. Baseline-available (Chrome/Edge/Safari/Firefox, 2024+).
 *        // If you must support older browsers, use
 *        // `@simplewebauthn/browser`'s `startRegistration(options)` instead
 *        // of hand-rolling the decode.
 *        publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options),
 *    });
 *
 *    const credentialJSON = (cred as PublicKeyCredential).toJSON();
 *    // ^ Use the credential's OWN `.toJSON()` (WebAuthn Level 3). Do NOT
 *    // hand-serialize `cred.rawId` / `cred.response.attestationObject` —
 *    // they're raw ArrayBuffers; JSON.stringify silently turns each into
 *    // `{}` instead of throwing, which is exactly why this bug is so easy
 *    // to ship. `startRegistration()`'s return value is already in this
 *    // JSON shape if you went the `@simplewebauthn/browser` route above.
 *
 *    await fetch('/api/auth/passkeys/registration/verify', {
 *        method: 'POST',
 *        headers: {'Content-Type': 'application/json'},
 *        body: JSON.stringify({credential: credentialJSON, name: 'My laptop'}),
 *    });
 *
 * 2. Authentication — usernameless login:
 *
 *    const options = await fetch('/api/auth/passkeys/authentication/options', {
 *        method: 'POST',
 *    }).then((r) => r.json()); // PublicKeyCredentialRequestOptionsJSON
 *
 *    const cred = await navigator.credentials.get({
 *        publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options),
 *    });
 *    const credentialJSON = (cred as PublicKeyCredential).toJSON();
 *
 *    const res = await fetch('/api/auth/passkeys/authentication/verify', {
 *        method: 'POST',
 *        headers: {'Content-Type': 'application/json'},
 *        body: JSON.stringify({credential: credentialJSON}),
 *    });
 *    const data = await res.json();
 *    if (data.mfaRequired) {
 *        // Same second step as a password login — collect a code and
 *        // POST it to /api/auth/mfa/verify. See routes/mfa/verify.ts.
 *    } else {
 *        // data.user / data.accessToken / data.accessTokenExpires — the
 *        // exact same shape POST /api/auth/login returns on success.
 *    }
 *
 * Common failure modes, in order of how often they actually happen:
 *   - Sending `cred.rawId` / `cred.response.*` directly instead of via
 *     `.toJSON()` — silently becomes `{}` through JSON.stringify.
 *   - Base64 instead of base64url (`+`/`/` instead of `-`/`_`, padding
 *     `=` not stripped) when hand-encoding instead of using `.toJSON()`.
 *   - Forgetting `credential.authenticatorAttachment` or
 *     `response.getTransports?.()` — optional fields some authenticators
 *     omit; don't assume they're always present when reading a credential
 *     back out, but do pass them through untouched if your code produced
 *     them.
 *   - Re-using a `PublicKeyCredentialCreationOptionsJSON`/`...RequestOptionsJSON`
 *     across multiple attempts — the challenge is single-use; always
 *     fetch a fresh one from the `*options*` route right before the
 *     `navigator.credentials.*` call.
 */

/** The exact JSON `navigator.credentials.create()`'s result serialises to. */
export interface PublicKeyCredentialCreationJSON {
    id: string;
    rawId: string; // base64url
    type: 'public-key';
    authenticatorAttachment?: 'platform' | 'cross-platform';
    clientExtensionResults?: Record<string, unknown>;
    response: {
        clientDataJSON: string; // base64url
        attestationObject: string; // base64url
        transports?: string[];
    };
}

/** The exact JSON `navigator.credentials.get()`'s result serialises to. */
export interface PublicKeyCredentialRequestJSON {
    id: string;
    rawId: string; // base64url
    type: 'public-key';
    authenticatorAttachment?: 'platform' | 'cross-platform';
    clientExtensionResults?: Record<string, unknown>;
    response: {
        clientDataJSON: string; // base64url
        authenticatorData: string; // base64url
        signature: string; // base64url
        userHandle?: string; // base64url
    };
}
