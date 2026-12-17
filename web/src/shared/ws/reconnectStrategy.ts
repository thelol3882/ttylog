/**
 * ReconnectStrategy — pure backoff/attempt-counting logic for the manager.
 *
 * Owns the reconnect attempt counter and computes the next delay using
 * exponential backoff capped at `maxReconnectDelay`. Has no knowledge of
 * timers, sockets, visibility, or any other application state — independently
 * unit-testable in isolation from the transport.
 */

export interface ReconnectStrategyOptions {
    /** Initial reconnect delay in ms. */
    reconnectDelay: number;
    /** Maximum reconnect delay in ms. */
    maxReconnectDelay: number;
    /** Maximum number of reconnect attempts before giving up. */
    maxReconnectAttempts: number;
}

export class ReconnectStrategy {
    private attempts = 0;
    private readonly options: ReconnectStrategyOptions;

    constructor(options: ReconnectStrategyOptions) {
        this.options = options;
    }

    /** Whether the attempt limit has been reached (no more retries allowed). */
    isExhausted(): boolean {
        return this.attempts >= this.options.maxReconnectAttempts;
    }

    /**
     * Compute the delay for the current attempt and advance the counter.
     * Must only be called when `isExhausted()` is false.
     */
    nextDelay(): number {
        const delay = Math.min(
            this.options.reconnectDelay * 2 ** this.attempts,
            this.options.maxReconnectDelay,
        );
        this.attempts += 1;
        return delay;
    }

    /** Reset the attempt counter (call after a successful connection). */
    reset(): void {
        this.attempts = 0;
    }
}
