import { formatEpollTimestamp } from "@/shared/lib/dates";
import type { EpollEvent, NotificationItem } from "../types";

export const EPOLL_FD = 4;

export function formatEpollKernelLine(params: {
  timestamp: string;
  title: string;
  body?: string;
  fd?: number;
}): string {
  const fd = params.fd ?? EPOLL_FD;
  const excerpt = params.body?.trim() ? ` -> "${params.body.trim().slice(0, 120)}"` : "";
  return `[${params.timestamp}] EPOLLIN fd=${fd} topic=notification :: ${params.title}${excerpt}`;
}

export function notificationToEpollEvent(item: NotificationItem): EpollEvent {
  const ts = formatEpollTimestamp(item.created_at);
  return {
    id: item.id,
    receivedAt: ts,
    fd: EPOLL_FD,
    topic: "notification",
    type: item.type,
    title: item.title,
    body: item.body ?? "",
    read: item.is_read,
    rawLine: formatEpollKernelLine({
      timestamp: ts,
      title: item.title,
      body: item.body,
    }),
  };
}

export function wsPayloadToEpollEvent(data: Record<string, unknown>): EpollEvent {
  const createdAt =
    typeof data.created_at === "string" ? data.created_at : new Date().toISOString();
  const ts = formatEpollTimestamp(createdAt);
  const title = typeof data.title === "string" ? data.title : "New notification";
  const body = typeof data.body === "string" ? data.body : "";
  const id = typeof data.id === "string" ? data.id : `${Date.now()}-${Math.random()}`;
  const type = typeof data.type === "string" ? data.type : "bbs.event";
  return {
    id,
    receivedAt: ts,
    fd: EPOLL_FD,
    topic: "notification",
    type,
    title,
    body,
    read: false,
    rawLine: formatEpollKernelLine({ timestamp: ts, title, body }),
  };
}
