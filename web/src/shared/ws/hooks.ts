'use client';

/**
 * React hooks over the gateway manager.
 *
 * - `useWs()`            — access the manager instance directly (e.g. to call `sendMessage`).
 * - `useWsState()`       — reactive connection state, for a live/offline indicator.
 * - `useSubscription()`  — subscribe to a topic with auto-cleanup on unmount/topic change.
 * - `useOnReconnect()`   — run a callback after a RE-open (not the first `open`); the
 *   usual reason is invalidating a REST cache that may have drifted while the socket
 *   was down.
 */

import {useContext, useEffect, useRef, useState} from 'react';

import {WsContext} from './context';
import type {ReconnectListener, TopicListener, WsConnectionState} from './types';

/** Access the `WebSocketManager` instance. Throws outside `<WsProvider>`. */
export function useWs() {
    const manager = useContext(WsContext);
    if (!manager) {
        throw new Error('useWs must be used within <WsProvider>');
    }
    return manager;
}

/** Reactive connection state (`'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed'`). */
export function useWsState(): WsConnectionState {
    const manager = useContext(WsContext);
    const [state, setState] = useState<WsConnectionState>(manager?.getState() ?? 'idle');

    useEffect(() => {
        if (!manager) return;
        return manager.onStateChange(setState);
    }, [manager]);

    return state;
}

/**
 * Subscribe to a gateway topic. `listener` receives `(type, data)` for every
 * server event on that topic. Automatically unsubscribes on unmount or when
 * `topic` changes. Pass `null` to skip subscribing (e.g. while an id param
 * hasn't resolved yet).
 *
 * @param topic     Topic string, e.g. `"articles." + articleId`
 * @param listener  Callback receiving `(type, data)`
 */
export function useSubscription(topic: string | null, listener: TopicListener): void {
    const manager = useContext(WsContext);
    const listenerRef = useRef(listener);

    useEffect(() => {
        listenerRef.current = listener;
    });

    useEffect(() => {
        if (!manager || !topic) return;
        const stableListener: TopicListener = (type, data) => {
            listenerRef.current(type, data);
        };
        return manager.subscribe(topic, stableListener);
    }, [manager, topic]);
}

/**
 * Run `listener` after every RECONNECT (never the first `open`). Typical use:
 * refetch a REST resource whose data may have drifted while the socket was
 * down, as a backstop to whatever snapshot the topic handler resends on
 * resubscribe.
 */
export function useOnReconnect(listener: ReconnectListener): void {
    const manager = useContext(WsContext);
    const listenerRef = useRef(listener);

    useEffect(() => {
        listenerRef.current = listener;
    });

    useEffect(() => {
        if (!manager) return;
        return manager.onReconnect(() => listenerRef.current());
    }, [manager]);
}
