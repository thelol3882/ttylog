"use client";

import { useTranslations } from "next-intl";
import { EPOLL_FD } from "../services/formatEpoll";
import type { EpollEvent } from "../types";

interface EpollDrawerProps {
  open: boolean;
  events: EpollEvent[];
  unreadCount: number;
  onAck: () => void;
  onClose: () => void;
}

export function EpollDrawer({ open, events, unreadCount, onAck, onClose }: EpollDrawerProps) {
  const t = useTranslations("notifications");
  if (!open) return null;

  return (
    <section
      aria-label="epoll interrupt panel"
      className="shrink-0 border-t border-[var(--tty-border)] bg-[var(--tty-drawer)]/95 px-3 py-2 text-xs backdrop-blur"
    >
      <div className="mb-1.5 flex items-center justify-between text-zinc-400">
        <div className="flex items-center gap-2">
          <span className="font-semibold text-amber-300">
            epoll_wait(fd={EPOLL_FD}, topic=notification)
          </span>
          <span className="text-zinc-600">::</span>
          <span>{t("pendingCount", { count: unreadCount })}</span>
        </div>
        <div className="flex items-center gap-2">
          {unreadCount > 0 ? (
            <button
              type="button"
              onClick={onAck}
              className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500/20"
            >
              ack
            </button>
          ) : null}
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-zinc-700 px-2 py-0.5 text-[11px] text-zinc-400 hover:border-zinc-500 hover:text-zinc-200"
          >
            Ctrl+E
          </button>
        </div>
      </div>

      <div className="max-h-36 space-y-1 overflow-y-auto pr-1 font-mono">
        {events.length === 0 ? (
          <div className="text-zinc-500">{t("emptyBuffer")}</div>
        ) : (
          events.map((ev) => (
            <div
              key={ev.id}
              className={`truncate ${ev.read ? "text-zinc-500" : "text-amber-200/95"}`}
            >
              <span className="text-zinc-500">[{ev.receivedAt}]</span>{" "}
              <span className={ev.read ? "text-zinc-500" : "font-semibold text-amber-400"}>
                EPOLLIN
              </span>{" "}
              <span className="text-cyan-400/90">fd={ev.fd}</span>{" "}
              <span className="text-zinc-500">topic={ev.topic} ::</span>{" "}
              <span className={ev.read ? "text-zinc-400" : "text-zinc-100"}>{ev.title}</span>
              {ev.body ? <span className="text-zinc-400"> -&gt; &quot;{ev.body}&quot;</span> : null}
            </div>
          ))
        )}
      </div>
    </section>
  );
}
