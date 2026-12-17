"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useTranslations } from "next-intl";
import {
  completeInput,
  redactHistoryCommand,
} from "../services/commandParser";
import type { InteractivePrompt, TerminalLine } from "../types";
import { AnsiLine } from "./AnsiLine";

const HISTORY_STORAGE_KEY = "ttylog_cmd_history_v1";
const MAX_HISTORY = 100;

interface TerminalShellProps {
  lines: TerminalLine[];
  nick: string | null;
  subdomain: string | null;
  busy: boolean;
  liveActive: boolean;
  interactivePrompt: InteractivePrompt | null;
  knownNicks: string[];
  locale: string;
  onExecute: (raw: string) => void;
  onInteractiveSubmit: (value: string) => void;
  onCancelSignal: () => void;
  onClear: () => void;
  onToggleEpoll: () => void;
  onTagClick: (tag: string) => void;
  onNickClick: (nick: string) => void;
  onPostClick: (seqId: number) => void;
  onSwitchLocale: (next: "en" | "ru") => void;
}

export function TerminalShell({
  lines,
  nick,
  subdomain,
  busy,
  liveActive,
  interactivePrompt,
  knownNicks,
  locale,
  onExecute,
  onInteractiveSubmit,
  onCancelSignal,
  onClear,
  onToggleEpoll,
  onTagClick,
  onNickClick,
  onPostClick,
  onSwitchLocale,
}: TerminalShellProps) {
  const t = useTranslations("terminal");
  const [input, setInput] = useState("");
  const [history, setHistory] = useState<string[]>(() => {
    if (typeof window === "undefined") return [];
    try {
      const saved = window.localStorage.getItem(HISTORY_STORAGE_KEY);
      return saved ? (JSON.parse(saved) as string[]) : [];
    } catch {
      return [];
    }
  });
  const [historyIndex, setHistoryIndex] = useState(-1);
  const [tabHint, setTabHint] = useState<string | null>(null);

  const viewportRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const el = viewportRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [lines, interactivePrompt, liveActive]);

  useEffect(() => {
    const onGlobalKeyDown = (e: globalThis.KeyboardEvent) => {
      if (!e.ctrlKey || e.metaKey || e.altKey) return;
      const key = e.key.toLowerCase();
      if (e.code === "KeyE" || key === "e") {
        e.preventDefault();
        onToggleEpoll();
        return;
      }
      if (e.code === "KeyL" || key === "l") {
        e.preventDefault();
        onClear();
        return;
      }
      if (e.code === "KeyC" || key === "c") {
        if (window.getSelection()?.toString()) return;
        e.preventDefault();
        setInput("");
        setHistoryIndex(-1);
        setTabHint(null);
        onCancelSignal();
      }
    };
    window.addEventListener("keydown", onGlobalKeyDown);
    return () => window.removeEventListener("keydown", onGlobalKeyDown);
  }, [onClear, onCancelSignal, onToggleEpoll]);

  const focusInput = () => {
    if (window.getSelection()?.toString()) return;
    inputRef.current?.focus();
  };

  const pushHistory = (raw: string) => {
    const redacted = redactHistoryCommand(raw);
    if (!redacted) return;
    setHistory((prev) => {
      const next = prev[prev.length - 1] === redacted ? prev : [...prev, redacted].slice(-MAX_HISTORY);
      try {
        window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore storage quota errors
      }
      return next;
    });
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      if (busy) return;
      const value = input;
      setInput("");
      setHistoryIndex(-1);
      setTabHint(null);
      if (interactivePrompt) {
        onInteractiveSubmit(value);
        return;
      }
      if (liveActive) return;
      pushHistory(value);
      onExecute(value);
      return;
    }

    if (interactivePrompt || liveActive) return;

    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (history.length === 0) return;
      const nextIdx = historyIndex === -1 ? history.length - 1 : Math.max(0, historyIndex - 1);
      setHistoryIndex(nextIdx);
      setInput(history[nextIdx] ?? "");
      setTabHint(null);
      return;
    }

    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (historyIndex === -1) return;
      if (historyIndex >= history.length - 1) {
        setHistoryIndex(-1);
        setInput("");
      } else {
        const nextIdx = historyIndex + 1;
        setHistoryIndex(nextIdx);
        setInput(history[nextIdx] ?? "");
      }
      setTabHint(null);
      return;
    }

    if (e.key === "Tab") {
      e.preventDefault();
      const { completed, candidates } = completeInput(input, knownNicks);
      if (completed !== input) {
        setInput(completed);
        setTabHint(null);
      } else if (candidates.length > 1) {
        setTabHint(candidates.slice(0, 8).join("  "));
      }
    }
  };

  const who = nick ?? "guest";

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-[#0d1117]">
      <header className="flex shrink-0 items-center justify-between border-b border-zinc-800/80 bg-[#0b0e14] px-3 py-1.5 text-xs select-none">
        <div className="flex items-center gap-2">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-500/70" />
            <span className="h-2.5 w-2.5 rounded-full bg-amber-400/70" />
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400/70" />
          </span>
          <svg
            aria-hidden
            viewBox="0 0 32 32"
            className="ml-1.5 h-4 w-4 shrink-0"
          >
            <rect width="32" height="32" rx="7" fill="#131922" stroke="#2B3545" strokeWidth="1.5" />
            <path d="M8 10.5L14.5 16L8 21.5" fill="none" stroke="#3FB950" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
            <line x1="16.5" y1="21.5" x2="23.5" y2="21.5" stroke="#38BDF8" strokeWidth="2.8" strokeLinecap="round" />
            <circle cx="23.5" cy="11" r="2.2" fill="#FBBF24" />
          </svg>
          <span className="font-semibold tracking-wide text-zinc-300">
            tty0 — {subdomain ? `${subdomain}.ttylog` : "ttylog.bbs"}
          </span>
          {interactivePrompt ? (
            <span className="rounded bg-fuchsia-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-fuchsia-300 ring-1 ring-fuchsia-500/30">
              TTY {interactivePrompt.kind.toUpperCase()}
            </span>
          ) : null}
        </div>
        <div className="flex items-center gap-2 text-zinc-500">
          <button
            type="button"
            onClick={() => onExecute("help")}
            className="rounded px-1.5 py-0.5 text-[11px] hover:bg-zinc-800 hover:text-zinc-200"
          >
            help
          </button>
          <button
            type="button"
            onClick={() => onExecute("feed")}
            className="rounded px-1.5 py-0.5 text-[11px] hover:bg-zinc-800 hover:text-zinc-200"
          >
            feed
          </button>
          <button
            type="button"
            onClick={() => onSwitchLocale(locale === "ru" ? "en" : "ru")}
            className="rounded border border-zinc-800 px-1.5 py-0.5 text-[11px] font-semibold uppercase text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
            title={t("switchLocale")}
          >
            {locale}
          </button>
        </div>
      </header>

      <div
        ref={viewportRef}
        onClick={focusInput}
        className="tty-scroll min-h-0 flex-1 overflow-y-auto px-4 py-3 font-mono text-[13.5px] text-zinc-200"
      >
        <div className="w-full space-y-0.5">
          {lines.map((line) => (
            <AnsiLine
              key={line.id}
              ansi={line.ansi}
              onTagClick={onTagClick}
              onNickClick={onNickClick}
              onPostClick={onPostClick}
            />
          ))}

          {tabHint ? (
            <div className="pt-1 text-xs text-zinc-500">
              <span className="text-cyan-400/80">candidates:</span> {tabHint}
            </div>
          ) : null}

          <div className="flex items-center gap-1.5 pt-2">
            {liveActive ? (
              <div className="flex items-center gap-2 text-cyan-300">
                <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-cyan-400" />
                <span>{t("livePrompt")}</span>
              </div>
            ) : interactivePrompt ? (
              <>
                <span className="shrink-0 font-semibold text-fuchsia-400">
                  [{interactivePrompt.kind}]
                </span>
                <span className="shrink-0 text-zinc-300">{interactivePrompt.label}</span>
                <input
                  ref={inputRef}
                  type={interactivePrompt.masked ? "password" : "text"}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  autoFocus
                  autoComplete="off"
                  spellCheck={false}
                  disabled={busy}
                  aria-label={interactivePrompt.label}
                  className="min-w-0 flex-1 bg-transparent font-mono text-[13.5px] text-zinc-100 caret-emerald-400 outline-none placeholder:text-zinc-600"
                  placeholder={interactivePrompt.masked ? "••••••••" : ""}
                />
              </>
            ) : (
              <>
                <span className="shrink-0 select-none">
                  <span className="font-semibold text-emerald-400">{who}</span>
                  <span className="text-zinc-500">@</span>
                  <span className="text-cyan-400">ttylog</span>
                  <span className="text-zinc-500">:~$</span>
                </span>
                <input
                  ref={inputRef}
                  type="text"
                  value={input}
                  onChange={(e) => {
                    setInput(e.target.value);
                    setTabHint(null);
                  }}
                  onKeyDown={handleKeyDown}
                  autoFocus
                  autoComplete="off"
                  autoCapitalize="off"
                  spellCheck={false}
                  disabled={busy}
                  aria-label={t("inputLabel")}
                  className="min-w-0 flex-1 bg-transparent font-mono text-[13.5px] text-zinc-100 caret-emerald-400 outline-none placeholder:text-zinc-600"
                  placeholder={busy ? "..." : t("inputPlaceholder")}
                />
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
