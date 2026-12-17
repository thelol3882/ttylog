/**
 * SubscriptionManager — topic subscription bookkeeping for the manager.
 *
 * Owns three pieces of state entirely within the subscription domain:
 *   - topicListeners   : topic → Set of active listener callbacks
 *   - subscribedTopics : topics the server has confirmed via `_system/subscribed`
 *   - desiredTopics    : topics that should be subscribed (replayed on reconnect)
 *
 * Has no knowledge of the WebSocket transport. Returns boolean signals so the
 * caller (the manager) can decide which wire frames to send — this class
 * never calls `send()` itself.
 *
 * Note on server-side topic aliasing: the backend gateway supports binding a
 * second Channels group to an already-subscribed topic
 * (`add_extra_group` / `ws-gateway/backend`'s registry) for cases like a
 * staff-only internal-notes channel layered on a chat topic. That's a
 * server-only concept — `handle_event` always resolves back to the canonical
 * parent topic before dispatch, so the client never sees a synthetic alias
 * topic string. Nothing here needs to model aliases.
 */

import type {TopicListener} from './types';

export class SubscriptionManager {
    /** Active listener callbacks per topic. */
    private topicListeners = new Map<string, Set<TopicListener>>();
    /** Topics the server has confirmed as subscribed. */
    private subscribedTopics = new Set<string>();
    /** Topics we want subscribed (re-sent on reconnect). */
    private desiredTopics = new Set<string>();

    /**
     * Add a listener for a topic.
     *
     * @returns `true` if a subscribe frame should be sent to the server
     *          (topic was not already server-confirmed), `false` otherwise.
     */
    addListener(topic: string, listener: TopicListener): boolean {
        let listeners = this.topicListeners.get(topic);
        if (!listeners) {
            listeners = new Set();
            this.topicListeners.set(topic, listeners);
        }
        listeners.add(listener);
        this.desiredTopics.add(topic);

        // Only request a subscribe if the server hasn't confirmed it yet.
        return !this.subscribedTopics.has(topic);
    }

    /**
     * Remove a listener for a topic.
     *
     * @returns `true` if an unsubscribe frame should be sent to the server
     *          (the last listener was removed and the server had confirmed
     *          the subscription), `false` otherwise.
     */
    removeListener(topic: string, listener: TopicListener): boolean {
        const listeners = this.topicListeners.get(topic);
        if (!listeners) return false;

        listeners.delete(listener);

        if (listeners.size > 0) {
            // Other listeners still active — nothing to tell the server.
            return false;
        }

        // Last listener removed — clean up all bookkeeping.
        this.topicListeners.delete(topic);
        this.desiredTopics.delete(topic);

        if (this.subscribedTopics.has(topic)) {
            this.subscribedTopics.delete(topic);
            return true; // Caller must send an unsubscribe frame.
        }

        return false;
    }

    /** Dispatch an incoming server event to all listeners registered for `topic`. */
    dispatch(topic: string, type: string, data: Record<string, unknown> | undefined): void {
        const listeners = this.topicListeners.get(topic);
        if (!listeners) return;

        for (const listener of listeners) {
            try {
                listener(type, data);
            } catch (err) {
                console.error(`[ws-gateway] listener error for topic "${topic}":`, err);
            }
        }
    }

    /** Mark a topic as server-confirmed (called when `_system/subscribed` arrives). */
    markSubscribed(topic: string): void {
        this.subscribedTopics.add(topic);
    }

    /**
     * Topics that should be re-subscribed after a reconnect: every desired
     * topic that STILL has at least one live listener. A topic whose last
     * listener unsubscribed while the socket was down is correctly excluded.
     */
    getResubscribeTopics(): string[] {
        const topics: string[] = [];
        for (const topic of this.desiredTopics) {
            if (this.topicListeners.has(topic)) {
                topics.push(topic);
            }
        }
        return topics;
    }

    /**
     * Clear the server-confirmed set (call when the socket closes, so every
     * currently-desired topic is re-sent as a fresh `subscribe` on reopen).
     */
    clearServerState(): void {
        this.subscribedTopics.clear();
    }

    /** Drop all bookkeeping (call on explicit `disconnect()`). */
    clear(): void {
        this.topicListeners.clear();
        this.subscribedTopics.clear();
        this.desiredTopics.clear();
    }
}
