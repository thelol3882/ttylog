"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useAuthSession } from "@/features/auth";
import {
  useCreatePostMutation,
  useLazyGetFeedQuery,
  useLazyGetPostQuery,
  useLazyGetPostRepliesQuery,
  useReplyToPostMutation,
  type PostItem,
} from "@/features/feed";
import {
  EpollDrawer,
  EpollStatusBar,
  useEpollNotifications,
} from "@/features/notifications";
import {
  useFollowUserMutation,
  useLazyGetWhoisQuery,
  useLazySearchNicksQuery,
  useUnfollowUserMutation,
  useUpdateBioMutation,
} from "@/features/profile";
import {
  TerminalShell,
  formatHelpManAnsi,
  formatMotdAnsi,
  formatPostAnsi,
  formatPromptEcho,
  formatSystemErr,
  formatSystemInfo,
  formatSystemOk,
  formatThreadAnsi,
  formatWhoisAnsi,
  parseCommand,
  redactHistoryCommand,
  type HelpTexts,
  type InteractivePrompt,
  type MotdTexts,
  type TerminalLine,
} from "@/features/terminal";
import { API_ERROR_CODES, extractApiError } from "@/shared/api/errorCodes";
import { env } from "@/shared/config/env";
import { useIsMobile } from "@/shared/hooks/useIsMobile";
import { useSubscription } from "@/shared/ws";
import { TerminalScreenMobile } from "./TerminalScreenMobile";

interface TerminalScreenWidgetProps {
  initialSubdomain: string | null;
}

let lineSeq = 0;
function makeLines(ansiList: string[]): TerminalLine[] {
  return ansiList.map((ansi) => ({ id: `l-${++lineSeq}`, ansi }));
}

export function TerminalScreenWidget({ initialSubdomain }: TerminalScreenWidgetProps) {
  const router = useRouter();
  const locale = useLocale();
  const isMobile = useIsMobile();
  const tCommon = useTranslations("common");
  const tWidget = useTranslations("widget.terminal-screen");

  const { user, isAuthenticated, login, register, logout } = useAuthSession();
  const epoll = useEpollNotifications(user?.id ?? null);

  const motdTexts: MotdTexts = useMemo(
    () => ({
      subtitle: tWidget("motd.subtitle"),
      subdomainFocus: tWidget("motd.subdomainFocus"),
      nodeInfo: tWidget("motd.nodeInfo"),
      startHint: tWidget("motd.startHint"),
    }),
    [tWidget],
  );

  const helpTexts: HelpTexts = useMemo(
    () => ({
      title: tWidget("help.title"),
      sectionIdentity: tWidget("help.sectionIdentity"),
      sectionTransmissions: tWidget("help.sectionTransmissions"),
      sectionGraph: tWidget("help.sectionGraph"),
      sectionShell: tWidget("help.sectionShell"),
      cmdRegister: tWidget("help.cmdRegister"),
      cmdLogin: tWidget("help.cmdLogin"),
      cmdLogout: tWidget("help.cmdLogout"),
      cmdWhois: tWidget("help.cmdWhois"),
      cmdBio: tWidget("help.cmdBio"),
      cmdPost: tWidget("help.cmdPost"),
      cmdFeed: tWidget("help.cmdFeed"),
      cmdReply: tWidget("help.cmdReply"),
      cmdThread: tWidget("help.cmdThread"),
      cmdLive: tWidget("help.cmdLive"),
      cmdFollow: tWidget("help.cmdFollow"),
      cmdEvents: tWidget("help.cmdEvents"),
      cmdAck: tWidget("help.cmdAck"),
      cmdClear: tWidget("help.cmdClear"),
      cmdLang: tWidget("help.cmdLang"),
      cmdShortcuts: tWidget("help.cmdShortcuts"),
    }),
    [tWidget],
  );

  const [lines, setLines] = useState<TerminalLine[]>(() =>
    makeLines(
      formatMotdAnsi({
        subdomain: initialSubdomain,
        baseDomain: env.baseDomain,
        texts: motdTexts,
      }),
    ),
  );
  const [busy, setBusy] = useState(false);
  const [liveActive, setLiveActive] = useState(false);
  const [interactivePrompt, setInteractivePrompt] = useState<InteractivePrompt | null>(null);
  const [knownNicks, setKnownNicks] = useState<string[]>([]);

  const [triggerFeed] = useLazyGetFeedQuery();
  const [triggerPost] = useLazyGetPostQuery();
  const [triggerPostReplies] = useLazyGetPostRepliesQuery();
  const [createPost] = useCreatePostMutation();
  const [replyToPost] = useReplyToPostMutation();
  const [triggerWhois] = useLazyGetWhoisQuery();
  const [updateBio] = useUpdateBioMutation();
  const [followUser] = useFollowUserMutation();
  const [unfollowUser] = useUnfollowUserMutation();
  const [triggerSearchNicks] = useLazySearchNicksQuery();

  const bootstrappedRef = useRef(false);
  const liveSeenRef = useRef<Set<number>>(new Set());

  const append = useCallback((...ansiLines: string[]) => {
    setLines((prev) => [...prev, ...makeLines(ansiLines)].slice(-600));
  }, []);

  const translateError = useCallback(
    (code: string, fallback: string) => {
      switch (code) {
        case API_ERROR_CODES.NICK_INVALID:
          return tCommon("errors.profiles.nick_invalid");
        case API_ERROR_CODES.NICK_RESERVED:
          return tCommon("errors.profiles.nick_reserved");
        case API_ERROR_CODES.NICK_TAKEN:
          return tCommon("errors.profiles.nick_taken");
        case API_ERROR_CODES.PROFILE_NOT_FOUND:
          return tCommon("errors.profiles.not_found");
        case API_ERROR_CODES.BIO_TOO_LONG:
          return tCommon("errors.profiles.bio_too_long");
        case API_ERROR_CODES.POST_NOT_FOUND:
          return tCommon("errors.posts.not_found");
        case API_ERROR_CODES.POST_EMPTY:
          return tCommon("errors.posts.empty");
        case API_ERROR_CODES.POST_TOO_LONG:
          return tCommon("errors.posts.too_long");
        case API_ERROR_CODES.CANNOT_FOLLOW_SELF:
          return tCommon("errors.follows.cannot_follow_self");
        case API_ERROR_CODES.ALREADY_FOLLOWING:
          return tCommon("errors.follows.already_following");
        case API_ERROR_CODES.NOT_FOLLOWING:
          return tCommon("errors.follows.not_following");
        case API_ERROR_CODES.INVALID_CREDENTIALS:
          return tCommon("errors.invalid_credentials");
        case API_ERROR_CODES.ACCOUNT_LOCKED:
          return tCommon("errors.account_locked");
        case API_ERROR_CODES.PASSWORD_TOO_WEAK:
          return tCommon("errors.password_too_weak");
        case API_ERROR_CODES.NOT_AUTHENTICATED:
          return tCommon("errors.not_authenticated");
        case API_ERROR_CODES.THROTTLED:
          return tCommon("errors.throttled");
        default:
          return fallback || tCommon("errors.error");
      }
    },
    [tCommon],
  );

  const refreshKnownNicks = useCallback(async () => {
    try {
      const res = await triggerSearchNicks({ prefix: "", limit: 30 }).unwrap();
      setKnownNicks(res.nicks);
    } catch {
      // non-fatal
    }
  }, [triggerSearchNicks]);

  useEffect(() => {
    let cancelled = false;
    void triggerSearchNicks({ prefix: "", limit: 30 })
      .unwrap()
      .then((res) => {
        if (!cancelled) setKnownNicks(res.nicks);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [triggerSearchNicks]);

  // Subdomain bootstrap: automatically inspect `<nick>.<domain>` profile + recent posts.
  useEffect(() => {
    if (!initialSubdomain || bootstrappedRef.current) return;
    bootstrappedRef.current = true;
    void (async () => {
      setBusy(true);
      append(formatSystemInfo(tWidget("loadingSubdomain", { nick: initialSubdomain })));
      try {
        const profile = await triggerWhois(initialSubdomain).unwrap();
        append(...formatWhoisAnsi(profile));
        const feed = await triggerFeed({ author: profile.nick, limit: 10 }).unwrap();
        if (feed.items.length === 0) {
          append(formatSystemInfo(tWidget("noPostsYet")));
        } else {
          append("");
          for (const item of feed.items) {
            append(...formatPostAnsi(item), "");
          }
        }
      } catch (err) {
        const { code, message } = extractApiError(err);
        append(formatSystemErr(code, translateError(code, message)));
      } finally {
        setBusy(false);
      }
    })();
  }, [initialSubdomain, append, tWidget, triggerWhois, triggerFeed, translateError]);

  // Real-time `feed.live` WebSocket subscription while `live` mode is active.
  useSubscription(liveActive && isAuthenticated ? "feed.live" : null, (type, data) => {
    if (type !== "post.created") return;
    const post = data as unknown as PostItem;
    if (liveSeenRef.current.has(post.seq_id)) return;
    liveSeenRef.current.add(post.seq_id);
    append(...formatPostAnsi(post, { live: true }), "");
  });

  // Polling fallback when an unauthenticated guest activates `live`.
  useEffect(() => {
    if (!liveActive || isAuthenticated) return;
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const feed = await triggerFeed({ limit: 10 }).unwrap();
          const fresh = [...feed.items]
            .reverse()
            .filter((item) => !liveSeenRef.current.has(item.seq_id));
          for (const item of fresh) {
            liveSeenRef.current.add(item.seq_id);
            append(...formatPostAnsi(item, { live: true }), "");
          }
        } catch {
          // ignore transient poll error
        }
      })();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [liveActive, isAuthenticated, triggerFeed, append]);

  const switchLocale = useCallback(
    async (next: "en" | "ru") => {
      await fetch("/api/locale", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ locale: next }),
      });
      router.refresh();
    },
    [router],
  );

  const handleInteractiveSubmit = useCallback(
    async (rawValue: string) => {
      if (!interactivePrompt) return;
      const val = interactivePrompt.masked ? rawValue : rawValue.trim();

      if (interactivePrompt.kind === "login") {
        if (interactivePrompt.step === "nick") {
          const clean = val.replace(/^@/, "").toLowerCase();
          if (!clean) {
            append(formatSystemErr("invalid", tWidget("emptyHandle")));
            return;
          }
          append(`\x1b[90m  handle: \x1b[92m@${clean}\x1b[0m`);
          setInteractivePrompt({
            kind: "login",
            step: "password",
            label: tWidget("promptPassword"),
            masked: true,
            nick: clean,
          });
          return;
        }
        if (interactivePrompt.step === "password") {
          append("\x1b[90m  password: ••••••••\x1b[0m");
          const nick = interactivePrompt.nick ?? "";
          setInteractivePrompt(null);
          setBusy(true);
          try {
            const res = await login(nick, val);
            if (res.ok && res.user) {
              append(formatSystemOk(tWidget("loggedIn", { nick: res.user.nick })));
              void refreshKnownNicks();
            } else {
              append(
                formatSystemErr(
                  res.errorCode ?? "invalid_credentials",
                  translateError(res.errorCode ?? "invalid_credentials", res.errorMessage ?? ""),
                ),
              );
            }
          } finally {
            setBusy(false);
          }
        }
        return;
      }

      // Interactive TTY register wizard: handle -> password -> confirm -> bio (optional).
      if (interactivePrompt.step === "nick") {
        const clean = val.replace(/^@/, "").toLowerCase();
        if (!clean) {
          append(formatSystemErr("invalid", tWidget("emptyHandle")));
          return;
        }
        append(`\x1b[90m  handle: \x1b[92m@${clean}\x1b[0m`);
        setInteractivePrompt({
          kind: "register",
          step: "password",
          label: tWidget("promptPasswordMin"),
          masked: true,
          nick: clean,
        });
      } else if (interactivePrompt.step === "password") {
        if (val.length < 8) {
          append(formatSystemErr("password_too_weak", translateError("password_too_weak", "")));
          return;
        }
        append("\x1b[90m  password: ••••••••\x1b[0m");
        setInteractivePrompt({
          kind: "register",
          step: "confirm",
          label: tWidget("promptConfirmPassword"),
          masked: true,
          nick: interactivePrompt.nick,
          password: val,
        });
      } else if (interactivePrompt.step === "confirm") {
        if (val !== interactivePrompt.password) {
          append(formatSystemErr("mismatch", tWidget("passwordMismatch")));
          setInteractivePrompt({
            kind: "register",
            step: "password",
            label: tWidget("promptPasswordMin"),
            masked: true,
            nick: interactivePrompt.nick,
          });
          return;
        }
        append("\x1b[90m  confirm:  ••••••••\x1b[0m");
        setInteractivePrompt({
          kind: "register",
          step: "bio",
          label: tWidget("promptBioOptional"),
          masked: false,
          nick: interactivePrompt.nick,
          password: interactivePrompt.password,
        });
      } else if (interactivePrompt.step === "bio") {
        const nick = interactivePrompt.nick ?? "";
        const password = interactivePrompt.password ?? "";
        const bio = val;
        if (bio) append(`\x1b[90m  bio:      \x1b[97m${bio}\x1b[0m`);
        setInteractivePrompt(null);
        setBusy(true);
        try {
          const res = await register(nick, password, bio);
          if (res.ok && res.user) {
            const url = res.profile?.subdomain_url ?? `${res.user.nick}.${env.baseDomain}`;
            append(
              formatSystemOk(tWidget("registered", { nick: res.user.nick, url })),
            );
            void refreshKnownNicks();
          } else {
            append(
              formatSystemErr(
                res.errorCode ?? "error",
                translateError(res.errorCode ?? "error", res.errorMessage ?? ""),
              ),
            );
          }
        } finally {
          setBusy(false);
        }
      }
    },
    [interactivePrompt, append, tWidget, login, register, translateError, refreshKnownNicks],
  );

  const executeCommand = useCallback(
    async (raw: string) => {
      const parsed = parseCommand(raw);
      if (parsed.type === "empty") return;

      const echoed = redactHistoryCommand(raw);
      if (parsed.type !== "clear") {
        append(formatPromptEcho(user?.nick ?? null, echoed));
      }

      if (parsed.type === "clear") {
        setLines([]);
        return;
      }

      if (parsed.type === "help") {
        append(...formatHelpManAnsi(helpTexts));
        return;
      }

      if (parsed.type === "error") {
        append(formatSystemErr("usage", parsed.message));
        return;
      }

      if (parsed.type === "unknown") {
        append(formatSystemErr("cmd", tWidget("unknownCommand", { cmd: parsed.raw })));
        return;
      }

      if (parsed.type === "lang") {
        if (parsed.locale === "en" || parsed.locale === "ru") {
          await switchLocale(parsed.locale);
          append(formatSystemOk(tWidget("localeChanged", { locale: parsed.locale })));
        } else {
          append(formatSystemErr("usage", "Usage: lang <en|ru>"));
        }
        return;
      }

      if (parsed.type === "login") {
        if (!parsed.nick) {
          append(formatSystemInfo(tWidget("ttyLoginStart")));
          setInteractivePrompt({
            kind: "login",
            step: "nick",
            label: tWidget("promptHandle"),
            masked: false,
          });
          return;
        }
        if (!parsed.password) {
          const clean = parsed.nick.replace(/^@/, "").toLowerCase();
          append(formatSystemInfo(tWidget("ttyLoginPassword", { nick: clean })));
          setInteractivePrompt({
            kind: "login",
            step: "password",
            label: tWidget("promptPassword"),
            masked: true,
            nick: clean,
          });
          return;
        }
        setBusy(true);
        try {
          const res = await login(parsed.nick, parsed.password);
          if (res.ok && res.user) {
            append(formatSystemOk(tWidget("loggedIn", { nick: res.user.nick })));
            void refreshKnownNicks();
          } else {
            append(
              formatSystemErr(
                res.errorCode ?? "invalid_credentials",
                translateError(res.errorCode ?? "invalid_credentials", res.errorMessage ?? ""),
              ),
            );
          }
        } finally {
          setBusy(false);
        }
        return;
      }

      if (parsed.type === "register") {
        if (!parsed.nick) {
          append(formatSystemInfo(tWidget("ttyRegisterStart")));
          setInteractivePrompt({
            kind: "register",
            step: "nick",
            label: tWidget("promptChooseHandle"),
            masked: false,
          });
          return;
        }
        if (!parsed.password) {
          const clean = parsed.nick.replace(/^@/, "").toLowerCase();
          append(formatSystemInfo(tWidget("ttyRegisterPassword", { nick: clean })));
          setInteractivePrompt({
            kind: "register",
            step: "password",
            label: tWidget("promptPasswordMin"),
            masked: true,
            nick: clean,
          });
          return;
        }
        setBusy(true);
        try {
          const res = await register(parsed.nick, parsed.password, parsed.bio ?? "");
          if (res.ok && res.user) {
            const url = res.profile?.subdomain_url ?? `${res.user.nick}.${env.baseDomain}`;
            append(formatSystemOk(tWidget("registered", { nick: res.user.nick, url })));
            void refreshKnownNicks();
          } else {
            append(
              formatSystemErr(
                res.errorCode ?? "error",
                translateError(res.errorCode ?? "error", res.errorMessage ?? ""),
              ),
            );
          }
        } finally {
          setBusy(false);
        }
        return;
      }

      if (parsed.type === "logout") {
        if (!isAuthenticated) {
          append(formatSystemInfo(tWidget("notLoggedIn")));
          return;
        }
        setBusy(true);
        try {
          const prevNick = user?.nick ?? "user";
          await logout();
          setLiveActive(false);
          append(formatSystemOk(tWidget("loggedOut", { nick: prevNick })));
        } finally {
          setBusy(false);
        }
        return;
      }

      if (parsed.type === "live") {
        setBusy(true);
        try {
          const snap = await triggerFeed({ limit: 5 }).unwrap();
          liveSeenRef.current = new Set(snap.items.map((p) => p.seq_id));
          append(
            formatSystemInfo(
              isAuthenticated ? tWidget("liveStartedWs") : tWidget("liveStartedPoll"),
            ),
          );
          for (const item of [...snap.items].reverse()) {
            append(...formatPostAnsi(item), "");
          }
          setLiveActive(true);
        } catch (err) {
          const { code, message } = extractApiError(err);
          append(formatSystemErr(code, translateError(code, message)));
        } finally {
          setBusy(false);
        }
        return;
      }

      if (parsed.type === "events") {
        if (parsed.watch) {
          epoll.toggleDrawer();
          append(formatSystemInfo(tWidget("epollToggled")));
          return;
        }
        if (!isAuthenticated) {
          append(formatSystemErr("not_authenticated", translateError("not_authenticated", "")));
          return;
        }
        setBusy(true);
        try {
          const unread = await epoll.refreshUnread();
          if (unread.length === 0) {
            append(formatSystemInfo(tWidget("noUnreadEvents")));
          } else {
            for (const ev of unread) {
              append(`\x1b[33m${ev.rawLine}\x1b[0m`);
            }
            append(formatSystemInfo(tWidget("ackHint")));
          }
        } finally {
          setBusy(false);
        }
        return;
      }

      if (parsed.type === "ack") {
        if (!isAuthenticated) {
          append(formatSystemErr("not_authenticated", translateError("not_authenticated", "")));
          return;
        }
        setBusy(true);
        try {
          const count = await epoll.ackAll();
          append(formatSystemOk(tWidget("ackedEvents", { count })));
        } catch (err) {
          const { code, message } = extractApiError(err);
          append(formatSystemErr(code, translateError(code, message)));
        } finally {
          setBusy(false);
        }
        return;
      }

      setBusy(true);
      try {
        switch (parsed.type) {
          case "feed": {
            const page = await triggerFeed({
              tag: parsed.tag,
              author: parsed.author,
              limit: parsed.limit,
            }).unwrap();
            if (page.items.length === 0) {
              append(formatSystemInfo(tWidget("emptyFeed")));
            } else {
              for (const item of page.items) {
                append(...formatPostAnsi(item), "");
              }
            }
            break;
          }
          case "post": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const created = await createPost({ body: parsed.body }).unwrap();
            append(formatSystemOk(tWidget("postPublished", { id: created.seq_id })));
            append(...formatPostAnsi(created));
            break;
          }
          case "reply": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const created = await replyToPost({
              seqId: parsed.postId,
              body: parsed.body,
            }).unwrap();
            append(
              formatSystemOk(
                tWidget("replyPublished", { id: created.seq_id, parentId: parsed.postId }),
              ),
            );
            append(...formatPostAnsi(created));
            break;
          }
          case "thread": {
            const [root, replies] = await Promise.all([
              triggerPost(parsed.postId).unwrap(),
              triggerPostReplies(parsed.postId).unwrap(),
            ]);
            append(...formatThreadAnsi(root, replies, tWidget("noRepliesYet")), "");
            break;
          }
          case "whois": {
            const target = parsed.nick ?? user?.nick ?? initialSubdomain;
            if (!target) {
              append(formatSystemErr("usage", "Usage: whois <nick>"));
              break;
            }
            const profile = await triggerWhois(target).unwrap();
            append(...formatWhoisAnsi(profile));
            break;
          }
          case "bio": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const updated = await updateBio({ bio: parsed.bio }).unwrap();
            append(formatSystemOk(tWidget("bioUpdated", { bio: updated.bio || "<empty>" })));
            break;
          }
          case "follow": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const res = await followUser(parsed.nick).unwrap();
            append(
              formatSystemOk(
                tWidget("followed", { nick: res.target_nick, count: res.followers_count }),
              ),
            );
            break;
          }
          case "unfollow": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const res = await unfollowUser(parsed.nick).unwrap();
            append(
              formatSystemOk(
                tWidget("unfollowed", { nick: res.target_nick, count: res.followers_count }),
              ),
            );
            break;
          }
        }
      } catch (err) {
        const { code, message } = extractApiError(err);
        append(formatSystemErr(code, translateError(code, message)));
      } finally {
        setBusy(false);
      }
    },
    [
      user?.nick,
      isAuthenticated,
      initialSubdomain,
      append,
      tWidget,
      helpTexts,
      switchLocale,
      login,
      register,
      logout,
      refreshKnownNicks,
      translateError,
      triggerFeed,
      triggerPost,
      triggerPostReplies,
      epoll,
      createPost,
      replyToPost,
      triggerWhois,
      updateBio,
      followUser,
      unfollowUser,
    ],
  );

  const handleCancelSignal = useCallback(() => {
    if (liveActive) {
      setLiveActive(false);
      append(formatSystemInfo("^C — " + tWidget("liveStopped")));
      return;
    }
    if (interactivePrompt) {
      setInteractivePrompt(null);
      append(formatSystemInfo("^C — " + tWidget("authAborted")));
      return;
    }
    append("\x1b[90m^C\x1b[0m");
  }, [liveActive, interactivePrompt, append, tWidget]);

  if (isMobile) {
    return (
      <TerminalScreenMobile
        subdomain={initialSubdomain}
        onSwitchLocale={(next) => void switchLocale(next)}
      />
    );
  }

  return (
    <main className="flex h-dvh w-full flex-col overflow-hidden bg-[#0d1117] text-zinc-100">
      <TerminalShell
        lines={lines}
        nick={user?.nick ?? null}
        subdomain={initialSubdomain}
        busy={busy}
        liveActive={liveActive}
        interactivePrompt={interactivePrompt}
        knownNicks={knownNicks}
        locale={locale}
        onExecute={(raw) => void executeCommand(raw)}
        onInteractiveSubmit={(val) => void handleInteractiveSubmit(val)}
        onCancelSignal={handleCancelSignal}
        onClear={() => setLines([])}
        onToggleEpoll={epoll.toggleDrawer}
        onTagClick={(tag) => void executeCommand(`feed --tag ${tag}`)}
        onNickClick={(nick) => void executeCommand(`whois ${nick}`)}
        onPostClick={(seqId) => void executeCommand(`thread ${seqId}`)}
        onSwitchLocale={(next) => void switchLocale(next)}
      />

      <EpollDrawer
        open={epoll.drawerOpen}
        events={epoll.events}
        unreadCount={epoll.unreadCount}
        onAck={() => {
          void epoll.ackAll().then((count) => {
            append(formatSystemOk(tWidget("ackedEvents", { count })));
          });
        }}
        onClose={() => epoll.setDrawerOpen(false)}
      />

      <EpollStatusBar
        nick={user?.nick ?? null}
        subdomain={initialSubdomain}
        wsState={epoll.wsState}
        unreadCount={epoll.unreadCount}
        drawerOpen={epoll.drawerOpen}
        liveActive={liveActive}
        onToggleDrawer={epoll.toggleDrawer}
      />
    </main>
  );
}
