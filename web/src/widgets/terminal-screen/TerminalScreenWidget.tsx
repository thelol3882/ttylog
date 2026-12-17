"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import {
  bffRegisterPasskey,
  bffRegenerateRecoveryCodes,
  bffTotpActivate,
  bffTotpConfirm,
  bffTotpDisable,
  bffTotpEnroll,
  bffTotpStatus,
  useAuthSession,
  useDeletePasskeyMutation,
  useLazyListPasskeysQuery,
  useLazyListSessionsQuery,
  useRevokeSessionMutation,
} from "@/features/auth";
import {
  useCreatePostMutation,
  useDeletePostMutation,
  useEditPostMutation,
  useLazyGetFeedQuery,
  useLazyGetPostQuery,
  useLazyGetPostRepliesQuery,
  useLazyGetTrendingTagsQuery,
  useLazyGetWhoOnlineQuery,
  useLikePostMutation,
  useReplyToPostMutation,
  useUnlikePostMutation,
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
  formatManPageAnsi,
  formatMotdAnsi,
  formatPasskeysAnsi,
  formatPostAnsi,
  formatPromptEcho,
  formatRecoveryCodesAnsi,
  formatSessionsAnsi,
  formatSystemErr,
  formatSystemInfo,
  formatSystemOk,
  formatTagsAnsi,
  formatThreadAnsi,
  formatWhoAnsi,
  formatWhoisAnsi,
  formatXmasTreeAnsi,
  isTerminalTheme,
  loadSavedSnowEnabled,
  loadSavedTheme,
  parseCommand,
  redactHistoryCommand,
  renderQrAnsi,
  saveSnowEnabled,
  saveTheme,
  splitChainedCommands,
  splitPipeGrep,
  stripAnsi,
  type HelpTexts,
  type InteractivePrompt,
  type ManPageTexts,
  type MotdTexts,
  type PasskeysFormatTexts,
  type PostFormatTexts,
  type SessionsFormatTexts,
  type TerminalLine,
  type TerminalTheme,
  type WhoFormatTexts,
  type WhoisFormatTexts,
} from "@/features/terminal";
import { API_ERROR_CODES, extractApiError } from "@/shared/api/errorCodes";
import { env } from "@/shared/config/env";
import { useIsMobile } from "@/shared/hooks/useIsMobile";
import { useSubscription } from "@/shared/ws";
import { TerminalScreenMobile } from "./TerminalScreenMobile";

interface TerminalScreenWidgetProps {
  initialSubdomain: string | null;
}

interface FeedCursorState {
  tag?: string;
  author?: string;
  following: boolean;
  limit: number;
  nextBeforeSeqId: number | null;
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

  const { user, isAuthenticated, login, verifyMfa, loginWithPasskey, register, logout } =
    useAuthSession();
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
      sectionSecurity: tWidget("help.sectionSecurity"),
      sectionShell: tWidget("help.sectionShell"),
      cmdRegister: tWidget("help.cmdRegister"),
      cmdLogin: tWidget("help.cmdLogin"),
      cmdLogout: tWidget("help.cmdLogout"),
      cmdWhois: tWidget("help.cmdWhois"),
      cmdWho: tWidget("help.cmdWho"),
      cmdBio: tWidget("help.cmdBio"),
      cmdPost: tWidget("help.cmdPost"),
      cmdFeed: tWidget("help.cmdFeed"),
      cmdMore: tWidget("help.cmdMore"),
      cmdGrep: tWidget("help.cmdGrep"),
      cmdReply: tWidget("help.cmdReply"),
      cmdThread: tWidget("help.cmdThread"),
      cmdEdit: tWidget("help.cmdEdit"),
      cmdRm: tWidget("help.cmdRm"),
      cmdLike: tWidget("help.cmdLike"),
      cmdTags: tWidget("help.cmdTags"),
      cmdLive: tWidget("help.cmdLive"),
      cmdFollow: tWidget("help.cmdFollow"),
      cmdEvents: tWidget("help.cmdEvents"),
      cmdAck: tWidget("help.cmdAck"),
      cmdMfa: tWidget("help.cmdMfa"),
      cmdPasskey: tWidget("help.cmdPasskey"),
      cmdSessions: tWidget("help.cmdSessions"),
      cmdTheme: tWidget("help.cmdTheme"),
      cmdSnow: tWidget("help.cmdSnow"),
      cmdTree: tWidget("help.cmdTree"),
      cmdMan: tWidget("help.cmdMan"),
      cmdClear: tWidget("help.cmdClear"),
      cmdLang: tWidget("help.cmdLang"),
      cmdShortcuts: tWidget("help.cmdShortcuts"),
    }),
    [tWidget],
  );

  const postTexts: PostFormatTexts = useMemo(
    () => ({
      edited: tWidget("fmt.edited"),
      replies: (count: number) => tWidget("fmt.repliesCount", { count }),
    }),
    [tWidget],
  );

  const whoisTexts: WhoisFormatTexts = useMemo(
    () => ({
      followingBadge: tWidget("fmt.followingBadge"),
      noBio: tWidget("fmt.noBio"),
      joined: tWidget("fmt.joined"),
      posts: tWidget("fmt.posts"),
      followers: tWidget("fmt.followers"),
      following: tWidget("fmt.following"),
    }),
    [tWidget],
  );

  const whoTexts: WhoFormatTexts = useMemo(
    () => ({
      active: tWidget("fmt.active"),
      idleSeconds: (seconds: number) => tWidget("fmt.idleSeconds", { seconds }),
    }),
    [tWidget],
  );

  const sessionsTexts: SessionsFormatTexts = useMemo(
    () => ({
      header: tWidget("fmt.activeSessions"),
      currentBadge: tWidget("fmt.currentBadge"),
      unknownDevice: tWidget("fmt.unknownDevice"),
    }),
    [tWidget],
  );

  const passkeysTexts: PasskeysFormatTexts = useMemo(
    () => ({
      header: tWidget("fmt.registeredPasskeys"),
      addedPrefix: tWidget("fmt.addedPrefix"),
    }),
    [tWidget],
  );

  const manPageTexts: ManPageTexts = useMemo(
    () => ({
      manualTitle: tWidget("man.manualTitle"),
      synopsisLabel: tWidget("man.synopsisLabel"),
      descriptionLabel: tWidget("man.descriptionLabel"),
      notFound: tWidget("man.notFound"),
      entries: {
        help: { synopsis: "help [| grep <term>]", body: tWidget("man.help") },
        man: { synopsis: "man <command>", body: tWidget("man.man") },
        register: { synopsis: "register [nick] [password] [bio]", body: tWidget("man.register") },
        login: { synopsis: "login [nick [password] | --passkey]", body: tWidget("man.login") },
        logout: { synopsis: "logout", body: tWidget("man.logout") },
        post: { synopsis: 'post "<text with #tags and @mentions>"', body: tWidget("man.post") },
        feed: {
          synopsis: "feed [--following] [--tag <tag>] [--author <nick>] [--limit <n>] [| grep <term>]",
          body: tWidget("man.feed"),
        },
        more: { synopsis: "more", body: tWidget("man.more") },
        grep: { synopsis: "grep <query>", body: tWidget("man.grep") },
        reply: { synopsis: 'reply <post_id> "<text>"', body: tWidget("man.reply") },
        thread: { synopsis: "thread <post_id>", body: tWidget("man.thread") },
        edit: { synopsis: 'edit <post_id> "<new text>"', body: tWidget("man.edit") },
        rm: { synopsis: "rm <post_id>", body: tWidget("man.rm") },
        like: { synopsis: "like <post_id>", body: tWidget("man.like") },
        unlike: { synopsis: "unlike <post_id>", body: tWidget("man.unlike") },
        tags: { synopsis: "tags [--all | --hours <n>]", body: tWidget("man.tags") },
        follow: { synopsis: "follow <nick>", body: tWidget("man.follow") },
        unfollow: { synopsis: "unfollow <nick>", body: tWidget("man.unfollow") },
        whois: { synopsis: "whois [nick]", body: tWidget("man.whois") },
        who: { synopsis: "who  (alias: finger)", body: tWidget("man.who") },
        bio: { synopsis: 'bio "<text>"', body: tWidget("man.bio") },
        live: { synopsis: "live", body: tWidget("man.live") },
        events: { synopsis: "events [--watch]", body: tWidget("man.events") },
        ack: { synopsis: "ack", body: tWidget("man.ack") },
        mfa: { synopsis: "mfa [status | enable | disable | codes]", body: tWidget("man.mfa") },
        passkey: {
          synopsis: "passkey [list | add [name] | rm <id> | login]",
          body: tWidget("man.passkey"),
        },
        sessions: { synopsis: "sessions [list | revoke <id>]", body: tWidget("man.sessions") },
        theme: { synopsis: "theme [obsidian | gruvbox | tokyo | phosphor]", body: tWidget("man.theme") },
        snow: { synopsis: "snow [on | off]", body: tWidget("man.snow") },
        tree: { synopsis: "tree  (aliases: xmas, newyear)", body: tWidget("man.tree") },
        lang: { synopsis: "lang <en | ru>", body: tWidget("man.lang") },
        clear: { synopsis: "clear  (Ctrl+L)", body: tWidget("man.clear") },
      },
    }),
    [tWidget],
  );

  const [theme, setTheme] = useState<TerminalTheme>(() => loadSavedTheme());
  const [snowEnabled, setSnowEnabled] = useState<boolean>(() => loadSavedSnowEnabled());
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
  const feedCursorRef = useRef<FeedCursorState | null>(null);

  const [triggerFeed] = useLazyGetFeedQuery();
  const [triggerPost] = useLazyGetPostQuery();
  const [triggerPostReplies] = useLazyGetPostRepliesQuery();
  const [triggerTrendingTags] = useLazyGetTrendingTagsQuery();
  const [triggerWhoOnline] = useLazyGetWhoOnlineQuery();
  const [createPost] = useCreatePostMutation();
  const [editPost] = useEditPostMutation();
  const [deletePost] = useDeletePostMutation();
  const [replyToPost] = useReplyToPostMutation();
  const [likePost] = useLikePostMutation();
  const [unlikePost] = useUnlikePostMutation();
  const [triggerWhois] = useLazyGetWhoisQuery();
  const [updateBio] = useUpdateBioMutation();
  const [followUser] = useFollowUserMutation();
  const [unfollowUser] = useUnfollowUserMutation();
  const [triggerSearchNicks] = useLazySearchNicksQuery();
  const [triggerListSessions] = useLazyListSessionsQuery();
  const [revokeSession] = useRevokeSessionMutation();
  const [triggerListPasskeys] = useLazyListPasskeysQuery();
  const [deletePasskey] = useDeletePasskeyMutation();

  const bootstrappedRef = useRef(false);
  const liveSeenRef = useRef<Set<number>>(new Set());

  const append = useCallback((...ansiLines: string[]) => {
    setLines((prev) => [...prev, ...makeLines(ansiLines)].slice(-800));
  }, []);

  const appendFiltered = useCallback(
    (ansiLines: string[], pipeGrep: string | null) => {
      if (!pipeGrep) {
        append(...ansiLines);
        return;
      }
      const needle = pipeGrep.toLowerCase();
      const matched = ansiLines.filter((line) => stripAnsi(line).toLowerCase().includes(needle));
      if (matched.length === 0) {
        append(formatSystemInfo(tWidget("grepEmpty", { query: pipeGrep })));
      } else {
        append(...matched);
      }
    },
    [append, tWidget],
  );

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
        case API_ERROR_CODES.POST_FORBIDDEN:
          return tCommon("errors.posts.forbidden");
        case API_ERROR_CODES.POST_VERSION_CONFLICT:
          return tCommon("errors.posts.version_conflict");
        case API_ERROR_CODES.ALREADY_LIKED:
          return tCommon("errors.posts.already_liked");
        case API_ERROR_CODES.NOT_LIKED:
          return tCommon("errors.posts.not_liked");
        case API_ERROR_CODES.CANNOT_FOLLOW_SELF:
          return tCommon("errors.follows.cannot_follow_self");
        case API_ERROR_CODES.ALREADY_FOLLOWING:
          return tCommon("errors.follows.already_following");
        case API_ERROR_CODES.NOT_FOLLOWING:
          return tCommon("errors.follows.not_following");
        case API_ERROR_CODES.INVALID_CREDENTIALS:
          return tCommon("errors.invalid_credentials");
        case API_ERROR_CODES.INVALID_MFA:
          return tCommon("errors.invalid_mfa");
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

  useEffect(() => {
    if (!initialSubdomain || bootstrappedRef.current) return;
    bootstrappedRef.current = true;
    void (async () => {
      setBusy(true);
      append(formatSystemInfo(tWidget("loadingSubdomain", { nick: initialSubdomain })));
      try {
        const profile = await triggerWhois(initialSubdomain).unwrap();
        append(...formatWhoisAnsi(profile, whoisTexts));
        const feed = await triggerFeed({ author: profile.nick, limit: 10 }).unwrap();
        if (feed.items.length === 0) {
          append(formatSystemInfo(tWidget("noPostsYet")));
        } else {
          append("");
          for (const item of feed.items) {
            append(...formatPostAnsi(item, { texts: postTexts }), "");
          }
        }
      } catch (err) {
        const { code, message } = extractApiError(err);
        append(formatSystemErr(code, translateError(code, message)));
      } finally {
        setBusy(false);
      }
    })();
  }, [
    initialSubdomain,
    append,
    tWidget,
    whoisTexts,
    postTexts,
    triggerWhois,
    triggerFeed,
    translateError,
  ]);

  useSubscription(liveActive && isAuthenticated ? "feed.live" : null, (type, data) => {
    if (type !== "post.created") return;
    const post = data as unknown as PostItem;
    if (liveSeenRef.current.has(post.seq_id)) return;
    liveSeenRef.current.add(post.seq_id);
    append(...formatPostAnsi(post, { live: true, texts: postTexts }), "");
  });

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
            append(...formatPostAnsi(item, { live: true, texts: postTexts }), "");
          }
        } catch {
          // ignore transient poll error
        }
      })();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [liveActive, isAuthenticated, triggerFeed, append, postTexts]);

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

      if (interactivePrompt.kind === "mfa_login") {
        setBusy(true);
        try {
          const res = await verifyMfa(val.trim());
          if (res.ok && res.user) {
            setInteractivePrompt(null);
            append(formatSystemOk(tWidget("loggedIn", { nick: res.user.nick })));
            void refreshKnownNicks();
          } else {
            append(
              formatSystemErr(
                res.errorCode ?? "invalid_mfa",
                translateError(res.errorCode ?? "invalid_mfa", res.errorMessage ?? ""),
              ),
            );
          }
        } finally {
          setBusy(false);
        }
        return;
      }

      if (interactivePrompt.kind === "mfa_enable") {
        if (interactivePrompt.step === "code") {
          setBusy(true);
          try {
            const res = await bffTotpConfirm(val.trim());
            if (!res.ok || !res.codes) {
              append(
                formatSystemErr(
                  res.errorCode ?? "invalid_mfa",
                  translateError(res.errorCode ?? "invalid_mfa", res.errorMessage ?? ""),
                ),
              );
              return;
            }
            append(...formatRecoveryCodesAnsi(res.codes, tWidget("mfaRecoveryWarning")));
            setInteractivePrompt({
              kind: "mfa_enable",
              step: "ack_codes",
              label: tWidget("promptMfaAckCodes"),
              masked: false,
            });
          } finally {
            setBusy(false);
          }
          return;
        }
        if (interactivePrompt.step === "ack_codes") {
          if (val.toLowerCase() !== "saved") {
            append(formatSystemInfo(tWidget("mfaAckRetry")));
            return;
          }
          setInteractivePrompt(null);
          setBusy(true);
          try {
            const res = await bffTotpActivate();
            if (res.ok) {
              append(formatSystemOk(tWidget("mfaActivated")));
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
      }

      if (interactivePrompt.kind === "mfa_disable" || interactivePrompt.kind === "mfa_codes") {
        const isDisable = interactivePrompt.kind === "mfa_disable";
        setInteractivePrompt(null);
        const trimmed = val.trim();
        const isTotpCode = /^\d{6}$/.test(trimmed) || /^[A-Za-z0-9]{4,5}-[A-Za-z0-9]{4,5}$/.test(trimmed);
        const proof = isTotpCode ? { code: trimmed } : { password: val };
        setBusy(true);
        try {
          if (isDisable) {
            const res = await bffTotpDisable(proof);
            if (res.ok) append(formatSystemOk(tWidget("mfaDisabled")));
            else {
              append(
                formatSystemErr(
                  res.errorCode ?? "error",
                  translateError(res.errorCode ?? "error", res.errorMessage ?? ""),
                ),
              );
            }
          } else {
            const res = await bffRegenerateRecoveryCodes(proof);
            if (res.ok && res.codes) {
              append(...formatRecoveryCodesAnsi(res.codes, tWidget("mfaRecoveryWarning")));
            } else {
              append(
                formatSystemErr(
                  res.errorCode ?? "error",
                  translateError(res.errorCode ?? "error", res.errorMessage ?? ""),
                ),
              );
            }
          }
        } finally {
          setBusy(false);
        }
        return;
      }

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
            if (res.ok && res.mfaRequired) {
              append(formatSystemInfo(tWidget("mfaChallenge")));
              setInteractivePrompt({
                kind: "mfa_login",
                step: "code",
                label: tWidget("promptMfaCode"),
                masked: false,
              });
            } else if (res.ok && res.user) {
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

      // Interactive TTY register wizard.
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
      }
    },
    [
      interactivePrompt,
      append,
      tWidget,
      login,
      verifyMfa,
      register,
      translateError,
      refreshKnownNicks,
    ],
  );

  const runPasskeyLogin = useCallback(async () => {
    append(formatSystemInfo(tWidget("passkeyStart")));
    setBusy(true);
    try {
      const res = await loginWithPasskey();
      if (res.ok && res.mfaRequired) {
        append(formatSystemInfo(tWidget("mfaChallenge")));
        setInteractivePrompt({
          kind: "mfa_login",
          step: "code",
          label: tWidget("promptMfaCode"),
          masked: false,
        });
      } else if (res.ok && res.user) {
        append(formatSystemOk(tWidget("loggedIn", { nick: res.user.nick })));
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
  }, [append, tWidget, loginWithPasskey, refreshKnownNicks, translateError]);

  const executeSingleCommand = useCallback(
    async (rawSegment: string) => {
      const { command, pipeGrep } = splitPipeGrep(rawSegment);
      const parsed = parseCommand(command);
      if (parsed.type === "empty") return;

      if (parsed.type === "clear") {
        setLines([]);
        return;
      }
      if (parsed.type === "help") {
        appendFiltered(formatHelpManAnsi(helpTexts), pipeGrep);
        return;
      }
      if (parsed.type === "man") {
        if (!parsed.command) {
          appendFiltered(formatHelpManAnsi(helpTexts), pipeGrep);
        } else {
          appendFiltered(formatManPageAnsi(parsed.command, manPageTexts), pipeGrep);
        }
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
      if (parsed.type === "theme") {
        if (!parsed.name) {
          append(formatSystemInfo(tWidget("themeCurrent", { theme })));
          return;
        }
        if (!isTerminalTheme(parsed.name)) {
          append(formatSystemErr("usage", tWidget("themeCurrent", { theme })));
          return;
        }
        setTheme(parsed.name);
        saveTheme(parsed.name);
        append(formatSystemOk(tWidget("themeChanged", { theme: parsed.name })));
        return;
      }
      if (parsed.type === "snow") {
        const next = parsed.mode ? parsed.mode === "on" : !snowEnabled;
        setSnowEnabled(next);
        saveSnowEnabled(next);
        append(formatSystemOk(next ? tWidget("snowOn") : tWidget("snowOff")));
        return;
      }
      if (parsed.type === "tree") {
        appendFiltered(formatXmasTreeAnsi(tWidget("xmasGreeting")), pipeGrep);
        return;
      }
      if (parsed.type === "lang") {
        if (parsed.locale === "en" || parsed.locale === "ru") {
          await switchLocale(parsed.locale);
          append(formatSystemOk(tWidget("localeChanged", { locale: parsed.locale })));
        } else {
          append(formatSystemErr("usage", tWidget("usageLang")));
        }
        return;
      }

      if (parsed.type === "login") {
        if (parsed.passkey) {
          await runPasskeyLogin();
          return;
        }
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
          if (res.ok && res.mfaRequired) {
            append(formatSystemInfo(tWidget("mfaChallenge")));
            setInteractivePrompt({
              kind: "mfa_login",
              step: "code",
              label: tWidget("promptMfaCode"),
              masked: false,
            });
          } else if (res.ok && res.user) {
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
            append(...formatPostAnsi(item, { texts: postTexts }), "");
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
            appendFiltered(
              unread.map((ev) => `\x1b[33m${ev.rawLine}\x1b[0m`),
              pipeGrep,
            );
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

      if (parsed.type === "mfa") {
        if (!isAuthenticated) {
          append(formatSystemErr("not_authenticated", translateError("not_authenticated", "")));
          return;
        }
        if (parsed.action === "status") {
          setBusy(true);
          try {
            const st = await bffTotpStatus();
            if (!st.ok) {
              append(
                formatSystemErr(
                  st.errorCode ?? "error",
                  translateError(st.errorCode ?? "error", st.errorMessage ?? ""),
                ),
              );
            } else {
              append(
                st.enabled
                  ? formatSystemOk(tWidget("mfaStatusOn"))
                  : formatSystemInfo(tWidget("mfaStatusOff")),
              );
            }
          } finally {
            setBusy(false);
          }
          return;
        }
        if (parsed.action === "enable") {
          setBusy(true);
          try {
            const res = await bffTotpEnroll();
            if (!res.ok || !res.otpauthUri) {
              append(
                formatSystemErr(
                  res.errorCode ?? "error",
                  translateError(res.errorCode ?? "error", res.errorMessage ?? ""),
                ),
              );
              return;
            }
            append(formatSystemInfo(tWidget("mfaEnrollIntro")), "");
            append(...renderQrAnsi(res.otpauthUri), "");
            append(
              `  \x1b[90m${tWidget("mfaSecretLabel")}:\x1b[0m \x1b[92m\x1b[1m${res.secret}\x1b[0m`,
              "",
            );
            setInteractivePrompt({
              kind: "mfa_enable",
              step: "code",
              label: tWidget("promptMfaConfirm"),
              masked: false,
            });
          } finally {
            setBusy(false);
          }
          return;
        }
        if (parsed.action === "disable") {
          setInteractivePrompt({
            kind: "mfa_disable",
            step: "proof",
            label: tWidget("promptMfaProof"),
            masked: true,
          });
          return;
        }
        if (parsed.action === "codes") {
          setInteractivePrompt({
            kind: "mfa_codes",
            step: "proof",
            label: tWidget("promptMfaProof"),
            masked: true,
          });
          return;
        }
      }

      if (parsed.type === "passkey") {
        if (parsed.action === "login") {
          await runPasskeyLogin();
          return;
        }
        if (!isAuthenticated) {
          append(formatSystemErr("not_authenticated", translateError("not_authenticated", "")));
          return;
        }
        setBusy(true);
        try {
          if (parsed.action === "add") {
            append(formatSystemInfo(tWidget("passkeyStart")));
            const res = await bffRegisterPasskey(parsed.arg);
            if (res.ok) {
              append(
                formatSystemOk(
                  tWidget("passkeyAdded", { name: res.name ?? "Passkey", id: res.id ?? "" }),
                ),
              );
            } else {
              append(
                formatSystemErr(
                  res.errorCode ?? "error",
                  translateError(res.errorCode ?? "error", res.errorMessage ?? ""),
                ),
              );
            }
          } else if (parsed.action === "list") {
            const page = await triggerListPasskeys().unwrap();
            if (page.results.length === 0) {
              append(formatSystemInfo(tWidget("passkeysEmpty")));
            } else {
              appendFiltered(formatPasskeysAnsi(page.results, passkeysTexts), pipeGrep);
            }
          } else if (parsed.action === "rm") {
            if (!parsed.arg) {
              append(formatSystemErr("usage", tWidget("usagePasskeyRm")));
              return;
            }
            await deletePasskey(parsed.arg).unwrap();
            append(formatSystemOk(tWidget("passkeyRemoved", { id: parsed.arg })));
          }
        } catch (err) {
          const { code, message } = extractApiError(err);
          append(formatSystemErr(code, translateError(code, message)));
        } finally {
          setBusy(false);
        }
        return;
      }

      if (parsed.type === "sessions") {
        if (!isAuthenticated) {
          append(formatSystemErr("not_authenticated", translateError("not_authenticated", "")));
          return;
        }
        setBusy(true);
        try {
          if (parsed.action === "list") {
            const page = await triggerListSessions().unwrap();
            if (page.results.length === 0) {
              append(formatSystemInfo(tWidget("sessionsEmpty")));
            } else {
              appendFiltered(formatSessionsAnsi(page.results, sessionsTexts), pipeGrep);
            }
          } else if (parsed.action === "revoke" && parsed.id) {
            await revokeSession(parsed.id).unwrap();
            append(formatSystemOk(tWidget("sessionRevoked", { id: parsed.id })));
          }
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
            if (parsed.following && !isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const page = await triggerFeed({
              tag: parsed.tag,
              author: parsed.author,
              following: parsed.following,
              limit: parsed.limit,
            }).unwrap();
            feedCursorRef.current = {
              tag: parsed.tag,
              author: parsed.author,
              following: parsed.following,
              limit: parsed.limit,
              nextBeforeSeqId: page.next_before_seq_id,
            };
            if (page.items.length === 0) {
              append(formatSystemInfo(tWidget("emptyFeed")));
            } else {
              const out: string[] = [];
              for (const item of page.items) out.push(...formatPostAnsi(item, { texts: postTexts }), "");
              appendFiltered(out, pipeGrep);
              if (page.next_before_seq_id) {
                append(formatSystemInfo(tWidget("moreHint")));
              }
            }
            break;
          }
          case "more": {
            const cursor = feedCursorRef.current;
            if (!cursor || !cursor.nextBeforeSeqId) {
              append(formatSystemInfo(tWidget("noMorePosts")));
              break;
            }
            const page = await triggerFeed({
              tag: cursor.tag,
              author: cursor.author,
              following: cursor.following,
              limit: cursor.limit,
              beforeSeqId: cursor.nextBeforeSeqId,
            }).unwrap();
            feedCursorRef.current = { ...cursor, nextBeforeSeqId: page.next_before_seq_id };
            if (page.items.length === 0) {
              append(formatSystemInfo(tWidget("noMorePosts")));
            } else {
              const out: string[] = [];
              for (const item of page.items) out.push(...formatPostAnsi(item, { texts: postTexts }), "");
              appendFiltered(out, pipeGrep);
              if (page.next_before_seq_id) {
                append(formatSystemInfo(tWidget("moreHint")));
              }
            }
            break;
          }
          case "grep": {
            const page = await triggerFeed({ q: parsed.query, limit: parsed.limit }).unwrap();
            if (page.items.length === 0) {
              append(formatSystemInfo(tWidget("grepEmpty", { query: parsed.query })));
            } else {
              const out: string[] = [];
              for (const item of page.items) out.push(...formatPostAnsi(item, { texts: postTexts }), "");
              appendFiltered(out, pipeGrep);
            }
            break;
          }
          case "tags": {
            const stats = await triggerTrendingTags({ hours: parsed.hours, limit: 15 }).unwrap();
            if (stats.length === 0) {
              append(formatSystemInfo(tWidget("tagsEmpty")));
            } else {
              appendFiltered(formatTagsAnsi(stats, tWidget("tagsHeader")), pipeGrep);
            }
            break;
          }
          case "who": {
            const res = await triggerWhoOnline().unwrap();
            if (res.online.length === 0) {
              append(formatSystemInfo(tWidget("whoEmpty")));
            } else {
              appendFiltered(
                formatWhoAnsi(res.online, tWidget("whoHeader", { count: res.count }), whoTexts),
                pipeGrep,
              );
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
            append(...formatPostAnsi(created, { texts: postTexts }));
            break;
          }
          case "edit": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const updated = await editPost({ seqId: parsed.postId, body: parsed.body }).unwrap();
            append(
              formatSystemOk(
                tWidget("postEdited", { id: updated.seq_id, version: updated.version }),
              ),
            );
            append(...formatPostAnsi(updated, { texts: postTexts }));
            break;
          }
          case "rm": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            await deletePost(parsed.postId).unwrap();
            append(formatSystemOk(tWidget("postDeleted", { id: parsed.postId })));
            break;
          }
          case "like": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const res = await likePost(parsed.postId).unwrap();
            append(
              formatSystemOk(
                tWidget("postLiked", { id: res.post_seq_id, count: res.likes_count }),
              ),
            );
            break;
          }
          case "unlike": {
            if (!isAuthenticated) {
              append(
                formatSystemErr("not_authenticated", translateError("not_authenticated", "")),
              );
              break;
            }
            const res = await unlikePost(parsed.postId).unwrap();
            append(
              formatSystemOk(
                tWidget("postUnliked", { id: res.post_seq_id, count: res.likes_count }),
              ),
            );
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
            append(...formatPostAnsi(created, { texts: postTexts }));
            break;
          }
          case "thread": {
            const [root, replies] = await Promise.all([
              triggerPost(parsed.postId).unwrap(),
              triggerPostReplies(parsed.postId).unwrap(),
            ]);
            appendFiltered(
              formatThreadAnsi(root, replies, tWidget("noRepliesYet"), postTexts),
              pipeGrep,
            );
            break;
          }
          case "whois": {
            const target = parsed.nick ?? user?.nick ?? initialSubdomain;
            if (!target) {
              append(formatSystemErr("usage", tWidget("usageWhois")));
              break;
            }
            const profile = await triggerWhois(target).unwrap();
            appendFiltered(formatWhoisAnsi(profile, whoisTexts), pipeGrep);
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
      theme,
      snowEnabled,
      append,
      appendFiltered,
      tWidget,
      helpTexts,
      manPageTexts,
      postTexts,
      whoisTexts,
      whoTexts,
      sessionsTexts,
      passkeysTexts,
      switchLocale,
      login,
      runPasskeyLogin,
      register,
      logout,
      refreshKnownNicks,
      translateError,
      triggerFeed,
      triggerPost,
      triggerPostReplies,
      triggerTrendingTags,
      triggerWhoOnline,
      triggerListPasskeys,
      deletePasskey,
      triggerListSessions,
      revokeSession,
      epoll,
      createPost,
      editPost,
      deletePost,
      likePost,
      unlikePost,
      replyToPost,
      triggerWhois,
      updateBio,
      followUser,
      unfollowUser,
    ],
  );

  const executeCommand = useCallback(
    async (raw: string) => {
      const trimmed = raw.trim();
      if (!trimmed) return;
      const chain = splitChainedCommands(trimmed);
      if (chain.length === 0) return;
      if (chain.length === 1 && parseCommand(splitPipeGrep(chain[0]!).command).type === "clear") {
        setLines([]);
        return;
      }
      append(formatPromptEcho(user?.nick ?? null, redactHistoryCommand(trimmed)));
      for (const segment of chain) {
        await executeSingleCommand(segment);
      }
    },
    [append, user?.nick, executeSingleCommand],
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
    <main
      data-theme={theme}
      className="flex h-dvh w-full flex-col overflow-hidden bg-[var(--tty-bg)] text-[var(--tty-fg)]"
    >
      <TerminalShell
        lines={lines}
        nick={user?.nick ?? null}
        subdomain={initialSubdomain}
        busy={busy}
        liveActive={liveActive}
        interactivePrompt={interactivePrompt}
        knownNicks={knownNicks}
        locale={locale}
        snowEnabled={snowEnabled}
        onExecute={(raw) => void executeCommand(raw)}
        onInteractiveSubmit={(val) => void handleInteractiveSubmit(val)}
        onCancelSignal={handleCancelSignal}
        onClear={() => setLines([])}
        onToggleEpoll={epoll.toggleDrawer}
        onToggleSnow={() => {
          setSnowEnabled((prev) => {
            const next = !prev;
            saveSnowEnabled(next);
            return next;
          });
        }}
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
