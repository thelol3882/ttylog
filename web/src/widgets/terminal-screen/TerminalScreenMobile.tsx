"use client";

import { useLocale, useTranslations } from "next-intl";
import { env } from "@/shared/config/env";

interface TerminalScreenMobileProps {
  subdomain: string | null;
  onSwitchLocale: (next: "en" | "ru") => void;
}

export function TerminalScreenMobile({
  subdomain,
  onSwitchLocale,
}: TerminalScreenMobileProps) {
  const locale = useLocale();
  const t = useTranslations("widget.terminal-screen");

  const host = subdomain
    ? `${subdomain}.${env.baseDomain || "localhost"}`
    : env.baseDomain || "localhost";
  const defaultPort = env.baseScheme === "https" ? "443" : "80";
  const portPart = env.webPort && env.webPort !== defaultPort ? `:${env.webPort}` : "";
  const url = `${env.baseScheme}://${host}${portPart}`;

  return (
    <main className="flex min-h-dvh flex-col justify-between bg-[#0d1117] px-6 py-6 font-mono text-zinc-100">
      <header className="flex items-center justify-between text-xs text-zinc-400">
        <span className="font-semibold text-emerald-400">tty0 // ttylog.bbs</span>
        <button
          type="button"
          onClick={() => onSwitchLocale(locale === "ru" ? "en" : "ru")}
          className="rounded border border-zinc-800 px-2 py-0.5 text-[11px] font-semibold uppercase text-zinc-300"
        >
          {locale}
        </button>
      </header>

      <section className="mx-auto flex max-w-sm flex-col items-center gap-4 text-center">
        <pre
          aria-hidden
          className="text-left text-xs leading-tight text-emerald-400/90 select-none"
        >
{`  ┌──────────────────────┐
  │ >_ ttylog.bbs        │
  │ [EPOLLIN] desktop    │
  └──────────┬───────────┘
         ────┴────`}
        </pre>

        <div className="rounded border border-amber-400/30 bg-amber-400/10 px-2.5 py-0.5 text-[11px] font-semibold text-amber-300">
          {t("mobile.badge")}
        </div>

        <h1 className="text-xl font-bold tracking-tight text-zinc-100">
          {t("mobile.title")}
        </h1>

        <p className="text-sm leading-relaxed text-zinc-400">
          {t("mobile.text")}
        </p>

        <div className="mt-2 w-full rounded-md border border-zinc-800 bg-[#0b0e14] px-3.5 py-2.5 text-left text-xs">
          <div className="mb-1 text-[11px] text-zinc-500">{t("mobile.curlHint")}</div>
          <code className="block break-all text-cyan-300">curl {url}</code>
        </div>
      </section>

      <footer className="text-center text-xs text-zinc-600">
        {host}
      </footer>
    </main>
  );
}
