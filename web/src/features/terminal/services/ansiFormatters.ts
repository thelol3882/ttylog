import { formatJoinedDate, formatPostTime } from "@/shared/lib/dates";
import type { PostDisplayData, WhoisDisplayData } from "../types";

const R = "\x1b[0m";
const B = "\x1b[1m";
const D = "\x1b[2m";
const CYAN = "\x1b[36m";
const BCYAN = "\x1b[96m";
const GREEN = "\x1b[32m";
const BGREEN = "\x1b[92m";
const AMBER = "\x1b[33m";
const MAGENTA = "\x1b[35m";
const RED = "\x1b[31m";
const WHITE = "\x1b[97m";
const GRAY = "\x1b[90m";

const BODY_TOKEN_RE = /(#[a-zA-Z0-9_-]{1,32}|@[a-zA-Z0-9-]{2,32})/g;

export function highlightBodyAnsi(text: string): string {
  return text.replace(BODY_TOKEN_RE, (token) => {
    if (token.startsWith("#")) return `${CYAN}${token}${R}`;
    return `${MAGENTA}${B}${token}${R}`;
  });
}

export function formatMotdAnsi(params: {
  subdomain: string | null;
  baseDomain: string;
}): string[] {
  const hostNote = params.subdomain
    ? `${CYAN}subdomain focus:${R} ${BGREEN}@${params.subdomain}${R} ${D}(${params.subdomain}.${params.baseDomain || "localhost"})${R}`
    : `${GRAY}node:${R} ${WHITE}tty0.bbs${R} ${D}· curl-ready ANSI · epoll ws-gateway${R}`;

  return [
    `${BGREEN}${B}  ┌┬┐┌┬┐┬ ┬┬  ┌─┐┌─┐${R}  ${GRAY}v0.1.0 // social terminal bbs${R}`,
    `${BGREEN}${B}   │  │ └┬┘│  │ ││ ┬${R}  ${hostNote}`,
    `${GREEN}   ┴  ┴  ┴ ┴─┘└─┘└─┘${R}  ${D}Type 'help' to start · 'register' or 'login' for TTY auth${R}`,
    `${GRAY}${"─".repeat(72)}${R}`,
  ];
}

export function formatHelpManAnsi(): string[] {
  const row = (cmd: string, desc: string) =>
    `  ${BCYAN}${cmd.padEnd(32)}${R}${WHITE}${desc}${R}`;

  return [
    `${B}${BGREEN}TTYLOG(1)${R}                   ${GRAY}BBS Terminal Reference${R}                   ${B}${BGREEN}TTYLOG(1)${R}`,
    "",
    `${AMBER}${B}IDENTITY (TTY interactive or one-liner)${R}`,
    row("register [nick] [password]", "Provision handle (interactive wizard if omitted)"),
    row("login [nick] [password]", "Open session (masked TTY password prompt)"),
    row("logout", "Revoke refresh family and terminate session"),
    row("whois [nick]", "Inspect profile card, counters & subdomain URL"),
    row('bio "<text>"', "Update your profile bio (max 280 chars)"),
    "",
    `${AMBER}${B}TRANSMISSIONS${R}`,
    row('post "<text>"', "Broadcast a post (supports #tags and @mentions)"),
    row("feed [--tag T] [--limit 20]", "Read global or filtered feed (--author <nick>)"),
    row('reply <id> "<text>"', "Reply to post #<id> (notifies author via epoll)"),
    row("live", "Stream incoming posts in real time (Ctrl+C exits)"),
    "",
    `${AMBER}${B}GRAPH & EPOLL NOTIFICATIONS${R}`,
    row("follow <nick> / unfollow <nick>", "Subscribe or unsubscribe from a handle"),
    row("events [--watch]", "List unread epoll events or toggle interrupt panel"),
    row("ack", "Acknowledge all unread notifications & reset counter"),
    "",
    `${AMBER}${B}SHELL & SHORTCUTS${R}`,
    row("clear  (Ctrl+L)", "Clear terminal viewport"),
    row("lang <en|ru>", "Switch interface locale (en / ru)"),
    row("Ctrl+E / Ctrl+C / Tab / ↑↓", "Toggle epoll drawer · abort/exit · complete · history"),
    "",
  ];
}

export function formatPromptEcho(nick: string | null, command: string): string {
  const who = nick ?? "guest";
  return `${BGREEN}${who}${GRAY}@${CYAN}ttylog${GRAY}:${WHITE}~$ ${WHITE}${command}${R}`;
}

export function formatSystemOk(message: string): string {
  return `${BGREEN}${B}[OK]${R} ${WHITE}${message}${R}`;
}

export function formatSystemInfo(message: string): string {
  return `${CYAN}[SYS]${R} ${GRAY}${message}${R}`;
}

export function formatSystemErr(code: string, message: string): string {
  return `${RED}${B}[ERR ${code}]${R} ${WHITE}${message}${R}`;
}

export function formatPostAnsi(post: PostDisplayData, opts?: { live?: boolean }): string[] {
  const liveTag = opts?.live ? `${BCYAN}${B}[LIVE]${R} ` : "";
  const replyRef = post.reply_to_seq_id
    ? ` ${GRAY}↳ #${post.reply_to_seq_id}${post.reply_to_nick ? ` @${post.reply_to_nick}` : ""}${R}`
    : "";
  const replyCount = post.reply_count > 0 ? ` ${D}[${post.reply_count} replies]${R}` : "";
  const header =
    `  ${liveTag}${AMBER}#${post.seq_id}${R} ` +
    `${BGREEN}${B}@${post.author_nick}${R}${replyRef}  ` +
    `${GRAY}${formatPostTime(post.created_at)}${R}${replyCount}`;
  const body = `    ${WHITE}${highlightBodyAnsi(post.body)}${R}`;
  return [header, body];
}

export function formatWhoisAnsi(profile: WhoisDisplayData): string[] {
  const border = `${GRAY}${"─".repeat(66)}${R}`;
  const followBadge = profile.is_following ? ` ${CYAN}[FOLLOWING]${R}` : "";
  const bioLine = profile.bio
    ? `  ${WHITE}${highlightBodyAnsi(profile.bio)}${R}`
    : `  ${D}<no bio set>${R}`;
  return [
    border,
    `  ${BGREEN}${B}@${profile.nick}${R}${followBadge}  ${D}${profile.subdomain_url}${R}`,
    bioLine,
    `  ${GRAY}joined:${R} ${WHITE}${formatJoinedDate(profile.created_at)}${R}` +
      `  ${GRAY}│${R} ${AMBER}${profile.posts_count}${R} posts` +
      `  ${GRAY}│${R} ${AMBER}${profile.followers_count}${R} followers` +
      `  ${GRAY}│${R} ${AMBER}${profile.following_count}${R} following`,
    `  ${GRAY}curl:${R} ${CYAN}curl ${profile.subdomain_url}${R}`,
    border,
  ];
}
