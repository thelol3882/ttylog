"use client";

import { useCallback, useEffect, useState } from "react";
import { useOnReconnect, useSubscription, useWsState } from "@/shared/ws";
import {
  useLazyListNotificationsQuery,
  useMarkAllNotificationsReadMutation,
} from "../api/notificationsApi";
import { notificationToEpollEvent, wsPayloadToEpollEvent } from "../services/formatEpoll";
import type { EpollEvent } from "../types";

export function useEpollNotifications(userId: string | null) {
  const wsState = useWsState();
  const [events, setEvents] = useState<EpollEvent[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const [triggerList] = useLazyListNotificationsQuery();
  const [markAllRead] = useMarkAllNotificationsReadMutation();

  const refreshUnread = useCallback(async (): Promise<EpollEvent[]> => {
    if (!userId) return [];
    try {
      const page = await triggerList({ unreadOnly: true, pageSize: 30 }).unwrap();
      const mapped = page.results.map(notificationToEpollEvent);
      setEvents(mapped);
      setUnreadCount(page.count);
      return mapped;
    } catch {
      return [];
    }
  }, [userId, triggerList]);

  useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    void triggerList({ unreadOnly: true, pageSize: 30 })
      .unwrap()
      .then((page) => {
        if (cancelled) return;
        setEvents(page.results.map(notificationToEpollEvent));
        setUnreadCount(page.count);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [userId, triggerList]);

  useOnReconnect(() => {
    void refreshUnread();
  });

  const topic = userId ? `notifications.${userId}` : null;
  useSubscription(topic, (type, data) => {
    if (type !== "notification.created" && type !== "notification.updated") return;
    const ev = wsPayloadToEpollEvent(data as Record<string, unknown>);
    setEvents((prev) => {
      if (prev.some((item) => item.id === ev.id)) return prev;
      return [ev, ...prev].slice(0, 50);
    });
    setUnreadCount((c) => c + 1);
  });

  const ackAll = useCallback(async (): Promise<number> => {
    if (!userId) return 0;
    const previous = unreadCount;
    await markAllRead().unwrap();
    setUnreadCount(0);
    setEvents((prev) => prev.map((e) => ({ ...e, read: true })));
    return previous;
  }, [userId, unreadCount, markAllRead]);

  const toggleDrawer = useCallback(() => {
    setDrawerOpen((open) => !open);
  }, []);

  return {
    wsState,
    events: userId ? events : [],
    unreadCount: userId ? unreadCount : 0,
    drawerOpen,
    setDrawerOpen,
    toggleDrawer,
    refreshUnread,
    ackAll,
  };
}
