"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { formatClockNow } from "@/shared/lib/dates";
import type { WsConnectionState } from "@/shared/ws";
import { EPOLL_FD } from "../services/formatEpoll";

interface EpollStatusBarProps {
  nick: string | null;
  subdomain: string | null;
  wsState: WsConnectionState;
  unreadCount: number;
  drawerOpen: boolean;
  liveActive: boolean;
  onToggleDrawer: () => void;
}

function wsLabel(state: WsConnectionState, authenticated: boolean): { text: string; tone: string } {
  if (!authenticated) return { text: "GUEST", tone: "text-zinc-500" };
  switch (state) {
    case "open":
      return { text: "CONNECTED", tone: "text-emerald-400" };
    case "connecting":
    case "reconnecting":
      return { text: state.toUpperCase(), tone: "text-amber-300" };
    default:
      return { text: "OFFLINE", tone: "text-rose-400" };
  }
}

export function EpollStatusBar({
  nick,
  subdomain,
  wsState,
  unreadCount,
  drawerOpen,
  liveActive,
  onToggleDrawer,
}: EpollStatusBarProps) {
  const t = useTranslations("notifications");
  const [clock, setClock] = useState("--:--:--");

  useEffect(() => {
    const update = () => setClock(formatClockNow());
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, []);

  const identity = nick ? `${nick}@ttylog` : "guest@ttylog";
  const ws = wsLabel(wsState, Boolean(nick));

  return (
    <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-[var(--tty-border)] bg-[var(--tty-chrome)] px-3 py-1.5 text-xs select-none">
      <div className="flex flex-wrap items-center gap-2 text-zinc-400">
        <span className="font-semibold text-emerald-400">[{identity}]</span>
        {subdomain ? (
          <>
            <span className="text-zinc-700">|</span>
            <span className="text-cyan-400">host:{subdomain}</span>
          </>
        ) : null}
        <span className="text-zinc-700">|</span>
        <span>
          ws: <span className={`font-semibold ${ws.tone}`}>{ws.text}</span>
        </span>
        <span className="text-zinc-700">|</span>
        <button
          type="button"
          onClick={onToggleDrawer}
          title={t("toggleHint")}
          className={`inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 transition-colors ${
            unreadCount > 0
              ? "bg-amber-400/15 font-semibold text-amber-300 ring-1 ring-amber-400/40 hover:bg-amber-400/25"
              : drawerOpen
                ? "bg-zinc-800 text-cyan-300"
                : "text-zinc-400 hover:bg-zinc-800/70 hover:text-zinc-200"
          }`}
        >
          {unreadCount > 0 ? (
            <>
              <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-amber-400" />
              <span>EPOLLIN [{unreadCount}]</span>
            </>
          ) : (
            <span>epoll_wait(fd={EPOLL_FD}): 0 events</span>
          )}
        </button>
        {liveActive ? (
          <>
            <span className="text-zinc-700">|</span>
            <span className="inline-flex items-center gap-1.5 font-semibold text-cyan-300">
              <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-cyan-400" />
              {t("liveBadge")}
            </span>
          </>
        ) : null}
      </div>

      <div className="flex items-center gap-3 text-zinc-500">
        <span className="hidden sm:inline">{t("shortcuts")}</span>
        <span className="font-medium tabular-nums text-zinc-300">{clock}</span>
      </div>
    </footer>
  );
}
