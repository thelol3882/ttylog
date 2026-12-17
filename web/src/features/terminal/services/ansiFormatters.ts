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

export interface MotdTexts {
  subtitle: string;
  subdomainFocus: string;
  nodeInfo: string;
  startHint: string;
}

export interface HelpTexts {
  title: string;
  sectionIdentity: string;
  sectionTransmissions: string;
  sectionGraph: string;
  sectionShell: string;
  cmdRegister: string;
  cmdLogin: string;
  cmdLogout: string;
  cmdWhois: string;
  cmdBio: string;
  cmdPost: string;
  cmdFeed: string;
  cmdReply: string;
  cmdThread: string;
  cmdLive: string;
  cmdFollow: string;
  cmdEvents: string;
  cmdAck: string;
  cmdClear: string;
  cmdLang: string;
  cmdShortcuts: string;
}

export function highlightBodyAnsi(text: string): string {
  return text.replace(BODY_TOKEN_RE, (token) => {
    if (token.startsWith("#")) return `${CYAN}${token}${R}`;
    return `${MAGENTA}${B}${token}${R}`;
  });
}

export function formatMotdAnsi(params: {
  subdomain: string | null;
  baseDomain: string;
  texts: MotdTexts;
}): string[] {
  const hostNote = params.subdomain
    ? `${CYAN}${params.texts.subdomainFocus}:${R} ${BGREEN}@${params.subdomain}${R} ${D}(${params.subdomain}.${params.baseDomain || "localhost"})${R}`
    : `${GRAY}node:${R} ${WHITE}tty0.bbs${R} ${D}· ${params.texts.nodeInfo}${R}`;

  return [
    `${BGREEN}${B}  ┌┬┐┌┬┐┬ ┬┬  ┌─┐┌─┐${R}  ${GRAY}v0.1.0 // ${params.texts.subtitle}${R}`,
    `${BGREEN}${B}   │  │ └┬┘│  │ ││ ┬${R}  ${hostNote}`,
    `${GREEN}   ┴  ┴  ┴ ┴─┘└─┘└─┘${R}  ${D}${params.texts.startHint}${R}`,
    `${GRAY}${"─".repeat(72)}${R}`,
  ];
}

export function formatHelpManAnsi(texts: HelpTexts): string[] {
  const row = (cmd: string, desc: string) =>
    `  ${BCYAN}${cmd.padEnd(32)}${R}${WHITE}${desc}${R}`;

  return [
    `${B}${BGREEN}TTYLOG(1)${R}                   ${GRAY}${texts.title}${R}                   ${B}${BGREEN}TTYLOG(1)${R}`,
    "",
    `${AMBER}${B}${texts.sectionIdentity}${R}`,
    row("register [nick] [password]", texts.cmdRegister),
    row("login [nick] [password]", texts.cmdLogin),
    row("logout", texts.cmdLogout),
    row("whois [nick]", texts.cmdWhois),
    row('bio "<text>"', texts.cmdBio),
    "",
    `${AMBER}${B}${texts.sectionTransmissions}${R}`,
    row('post "<text>"', texts.cmdPost),
    row("feed [--tag T] [--limit 20]", texts.cmdFeed),
    row('reply <id> "<text>"', texts.cmdReply),
    row("thread <id>", texts.cmdThread),
    row("live", texts.cmdLive),
    "",
    `${AMBER}${B}${texts.sectionGraph}${R}`,
    row("follow <nick> / unfollow <nick>", texts.cmdFollow),
    row("events [--watch]", texts.cmdEvents),
    row("ack", texts.cmdAck),
    "",
    `${AMBER}${B}${texts.sectionShell}${R}`,
    row("clear  (Ctrl+L)", texts.cmdClear),
    row("lang <en|ru>", texts.cmdLang),
    row("Ctrl+E / Ctrl+C / Tab / ↑↓", texts.cmdShortcuts),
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

export function formatThreadAnsi(
  root: PostDisplayData,
  replies: PostDisplayData[],
  noRepliesText: string,
): string[] {
  const lines: string[] = [...formatPostAnsi(root)];
  if (replies.length === 0) {
    lines.push(`    ${GRAY}└─ ${D}${noRepliesText}${R}`);
    return lines;
  }
  replies.forEach((reply, idx) => {
    const isLast = idx === replies.length - 1;
    const branch = isLast ? "└─" : "├─";
    const stem = isLast ? "  " : "│ ";
    lines.push(
      `    ${GRAY}${branch}${R} ${AMBER}#${reply.seq_id}${R} ` +
        `${BGREEN}${B}@${reply.author_nick}${R}  ${GRAY}${formatPostTime(reply.created_at)}${R}`,
    );
    lines.push(`    ${GRAY}${stem}${R}   ${WHITE}${highlightBodyAnsi(reply.body)}${R}`);
  });
  return lines;
}
