import { formatJoinedDate, formatPostTime } from "@/shared/lib/dates";
import type {
  OnlineUserDisplay,
  PasskeyDisplay,
  PostDisplayData,
  SessionDisplay,
  TagStatDisplay,
  WhoisDisplayData,
} from "../types";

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
const STRIP_ANSI_RE = /\x1b\[[0-9;]*m/g;

export function stripAnsi(text: string): string {
  return text.replace(STRIP_ANSI_RE, "");
}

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
  sectionSecurity: string;
  sectionShell: string;
  cmdRegister: string;
  cmdLogin: string;
  cmdLogout: string;
  cmdWhois: string;
  cmdWho: string;
  cmdBio: string;
  cmdPost: string;
  cmdFeed: string;
  cmdMore: string;
  cmdGrep: string;
  cmdReply: string;
  cmdThread: string;
  cmdEdit: string;
  cmdRm: string;
  cmdLike: string;
  cmdTags: string;
  cmdLive: string;
  cmdFollow: string;
  cmdEvents: string;
  cmdAck: string;
  cmdMfa: string;
  cmdPasskey: string;
  cmdSessions: string;
  cmdTheme: string;
  cmdSnow: string;
  cmdTree: string;
  cmdMan: string;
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
    `${BGREEN}${B}  ┌┬┐┌┬┐┬ ┬┬  ┌─┐┌─┐${R}  ${GRAY}v0.2.0 // ${params.texts.subtitle}${R}`,
    `${BGREEN}${B}   │  │ └┬┘│  │ ││ ┬${R}  ${hostNote}`,
    `${GREEN}   ┴  ┴  ┴ ┴─┘└─┘└─┘${R}  ${D}${params.texts.startHint}${R}`,
    `${GRAY}${"─".repeat(76)}${R}`,
  ];
}

export function formatHelpManAnsi(texts: HelpTexts): string[] {
  const row = (cmd: string, desc: string) =>
    `  ${BCYAN}${cmd.padEnd(36)}${R}${WHITE}${desc}${R}`;

  return [
    `${B}${BGREEN}TTYLOG(1)${R}                     ${GRAY}${texts.title}${R}                     ${B}${BGREEN}TTYLOG(1)${R}`,
    "",
    `${AMBER}${B}${texts.sectionIdentity}${R}`,
    row("register [nick] [password]", texts.cmdRegister),
    row("login [nick | --passkey]", texts.cmdLogin),
    row("logout", texts.cmdLogout),
    row("whois [nick]", texts.cmdWhois),
    row("who  (finger)", texts.cmdWho),
    row('bio "<text>"', texts.cmdBio),
    "",
    `${AMBER}${B}${texts.sectionTransmissions}${R}`,
    row('post "<text>"', texts.cmdPost),
    row("feed [--following] [--tag T] [-n N]", texts.cmdFeed),
    row("more", texts.cmdMore),
    row("grep <query>", texts.cmdGrep),
    row('reply <id> "<text>"', texts.cmdReply),
    row("thread <id>", texts.cmdThread),
    row('edit <id> "<text>"', texts.cmdEdit),
    row("rm <id>", texts.cmdRm),
    row("like <id> / unlike <id>", texts.cmdLike),
    row("tags [--all]", texts.cmdTags),
    row("live", texts.cmdLive),
    "",
    `${AMBER}${B}${texts.sectionGraph}${R}`,
    row("follow <nick> / unfollow <nick>", texts.cmdFollow),
    row("events [--watch]", texts.cmdEvents),
    row("ack", texts.cmdAck),
    "",
    `${AMBER}${B}${texts.sectionSecurity}${R}`,
    row("mfa [status|enable|disable|codes]", texts.cmdMfa),
    row("passkey [list|add [name]|rm|login]", texts.cmdPasskey),
    row("sessions [list|revoke <id>]", texts.cmdSessions),
    "",
    `${AMBER}${B}${texts.sectionShell}${R}`,
    row("theme [obsidian|gruvbox|tokyo|phosphor]", texts.cmdTheme),
    row("snow [on|off]", texts.cmdSnow),
    row("tree", texts.cmdTree),
    row("man <command>", texts.cmdMan),
    row("clear  (Ctrl+L)", texts.cmdClear),
    row("lang <en|ru>", texts.cmdLang),
    row("Ctrl+E / Ctrl+C / Tab / && / | grep", texts.cmdShortcuts),
    "",
  ];
}

export interface ManPageTexts {
  manualTitle: string;
  synopsisLabel: string;
  descriptionLabel: string;
  notFound: string;
  entries: Record<string, { synopsis: string; body: string }>;
}

export interface PostFormatTexts {
  edited: string;
  replies: (count: number) => string;
}

export interface WhoisFormatTexts {
  followingBadge: string;
  noBio: string;
  joined: string;
  posts: string;
  followers: string;
  following: string;
}

export interface WhoFormatTexts {
  active: string;
  idleSeconds: (seconds: number) => string;
}

export interface SessionsFormatTexts {
  header: string;
  currentBadge: string;
  unknownDevice: string;
}

export interface PasskeysFormatTexts {
  header: string;
  addedPrefix: string;
}

const MAN_ALIASES: Record<string, string> = {
  "?": "help",
  finger: "who",
  search: "grep",
  del: "rm",
  delete: "rm",
  show: "thread",
  cat: "thread",
  "+1": "like",
  passkeys: "passkey",
  xmas: "tree",
  newyear: "tree",
  cls: "clear",
  exit: "logout",
};

export function formatManPageAnsi(command: string, texts: ManPageTexts): string[] {
  const canonical = MAN_ALIASES[command] ?? command;
  const entry = texts.entries[canonical];
  if (!entry) {
    return [
      `${AMBER}${B}MANUAL:${R} ${WHITE}${command}${R}`,
      `  ${GRAY}${texts.notFound}${R}`,
      "",
    ];
  }
  return [
    `${B}${BGREEN}${canonical.toUpperCase()}(1)${R}  ${GRAY}${texts.manualTitle}${R}`,
    "",
    `  ${AMBER}${B}${texts.synopsisLabel}${R}`,
    `    ${BCYAN}${entry.synopsis}${R}`,
    "",
    `  ${AMBER}${B}${texts.descriptionLabel}${R}`,
    ...entry.body.split("\n").map((line) => `    ${WHITE}${line}${R}`),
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

export function formatPostAnsi(
  post: PostDisplayData,
  opts?: { live?: boolean; texts?: PostFormatTexts },
): string[] {
  const liveTag = opts?.live ? `${BCYAN}${B}[LIVE]${R} ` : "";
  const replyRef = post.reply_to_seq_id
    ? ` ${GRAY}↳ #${post.reply_to_seq_id}${post.reply_to_nick ? ` @${post.reply_to_nick}` : ""}${R}`
    : "";
  const editedLabel = opts?.texts?.edited ?? "edited";
  const editedTag = post.edited ? ` ${D}(${editedLabel})${R}` : "";
  const likesCount = post.likes_count ?? 0;
  const likesTag =
    likesCount > 0
      ? `  ${post.liked_by_me ? RED : GRAY}♥ ${likesCount}${R}`
      : "";
  const replyText = opts?.texts
    ? opts.texts.replies(post.reply_count)
    : `${post.reply_count} replies`;
  const replyCount = post.reply_count > 0 ? `  ${D}[${replyText}]${R}` : "";
  const header =
    `  ${liveTag}${AMBER}#${post.seq_id}${R} ` +
    `${BGREEN}${B}@${post.author_nick}${R}${replyRef}  ` +
    `${GRAY}${formatPostTime(post.created_at)}${R}${editedTag}${likesTag}${replyCount}`;
  const body = `    ${WHITE}${highlightBodyAnsi(post.body)}${R}`;
  return [header, body];
}

export function formatWhoisAnsi(profile: WhoisDisplayData, texts: WhoisFormatTexts): string[] {
  const border = `${GRAY}${"─".repeat(66)}${R}`;
  const followBadge = profile.is_following ? ` ${CYAN}[${texts.followingBadge}]${R}` : "";
  const bioLine = profile.bio
    ? `  ${WHITE}${highlightBodyAnsi(profile.bio)}${R}`
    : `  ${D}${texts.noBio}${R}`;
  return [
    border,
    `  ${BGREEN}${B}@${profile.nick}${R}${followBadge}  ${D}${profile.subdomain_url}${R}`,
    bioLine,
    `  ${GRAY}${texts.joined}:${R} ${WHITE}${formatJoinedDate(profile.created_at)}${R}` +
      `  ${GRAY}│${R} ${AMBER}${profile.posts_count}${R} ${texts.posts}` +
      `  ${GRAY}│${R} ${AMBER}${profile.followers_count}${R} ${texts.followers}` +
      `  ${GRAY}│${R} ${AMBER}${profile.following_count}${R} ${texts.following}`,
    `  ${GRAY}curl:${R} ${CYAN}curl ${profile.subdomain_url}${R}`,
    border,
  ];
}

export function formatThreadAnsi(
  root: PostDisplayData,
  replies: PostDisplayData[],
  noRepliesText: string,
  postTexts?: PostFormatTexts,
): string[] {
  const lines: string[] = [...formatPostAnsi(root, { texts: postTexts })];
  if (replies.length === 0) {
    lines.push(`    ${GRAY}└─ ${D}${noRepliesText}${R}`);
    return lines;
  }

  const childrenByParent = new Map<number, PostDisplayData[]>();
  const knownIds = new Set<number>([root.seq_id, ...replies.map((r) => r.seq_id)]);
  for (const r of replies) {
    const parentId =
      r.reply_to_seq_id && knownIds.has(r.reply_to_seq_id) ? r.reply_to_seq_id : root.seq_id;
    const bucket = childrenByParent.get(parentId);
    if (bucket) bucket.push(r);
    else childrenByParent.set(parentId, [r]);
  }

  const visited = new Set<number>([root.seq_id]);
  const renderBranch = (parentId: number, prefix: string) => {
    const children = childrenByParent.get(parentId) ?? [];
    children.forEach((reply, idx) => {
      if (visited.has(reply.seq_id)) return;
      visited.add(reply.seq_id);
      const isLast = idx === children.length - 1;
      const branch = isLast ? "└─" : "├─";
      const stem = isLast ? "   " : "│  ";
      const editedLabel = postTexts?.edited ?? "edited";
      const editedTag = reply.edited ? ` ${D}(${editedLabel})${R}` : "";
      const likes = (reply.likes_count ?? 0) > 0 ? `  ${reply.liked_by_me ? RED : GRAY}♥ ${reply.likes_count}${R}` : "";
      lines.push(
        `${prefix}${GRAY}${branch}${R} ${AMBER}#${reply.seq_id}${R} ` +
          `${BGREEN}${B}@${reply.author_nick}${R}  ${GRAY}${formatPostTime(reply.created_at)}${R}${editedTag}${likes}`,
      );
      lines.push(`${prefix}${GRAY}${stem}${R}  ${WHITE}${highlightBodyAnsi(reply.body)}${R}`);
      renderBranch(reply.seq_id, `${prefix}${GRAY}${stem}${R}  `);
    });
  };

  renderBranch(root.seq_id, "    ");
  return lines;
}

export function formatTagsAnsi(tags: TagStatDisplay[], title: string): string[] {
  const lines = [`  ${AMBER}${B}${title}${R}`];
  for (const item of tags) {
    const bar = "▪".repeat(Math.min(20, Math.max(1, item.posts_count)));
    lines.push(
      `    ${CYAN}#${item.tag.padEnd(20)}${R} ${AMBER}${String(item.posts_count).padStart(3)}${R}  ${GREEN}${bar}${R}`,
    );
  }
  return lines;
}

export function formatWhoAnsi(
  users: OnlineUserDisplay[],
  title: string,
  texts: WhoFormatTexts,
): string[] {
  const lines = [`  ${BGREEN}${B}${title}${R}`];
  for (const u of users) {
    const idle = u.idle_seconds < 5 ? texts.active : texts.idleSeconds(u.idle_seconds);
    lines.push(`    ${BGREEN}●${R} ${WHITE}@${u.nick.padEnd(20)}${R} ${GRAY}${idle}${R}`);
  }
  return lines;
}

export function formatSessionsAnsi(
  sessions: SessionDisplay[],
  texts: SessionsFormatTexts,
): string[] {
  const lines = [`  ${AMBER}${B}${texts.header}${R}`];
  for (const s of sessions) {
    const badge = s.is_current ? ` ${BGREEN}[${texts.currentBadge}]${R}` : "";
    const dev = s.device_name || texts.unknownDevice;
    const ip = s.ip_address || "-";
    lines.push(
      `    ${CYAN}${s.id}${R}${badge}  ${WHITE}${dev}${R}  ${GRAY}${ip} · ${formatPostTime(s.last_used_at || s.created_at)}${R}`,
    );
  }
  return lines;
}

export function formatPasskeysAnsi(
  passkeys: PasskeyDisplay[],
  texts: PasskeysFormatTexts,
): string[] {
  const lines = [`  ${AMBER}${B}${texts.header}${R}`];
  for (const p of passkeys) {
    lines.push(
      `    ${CYAN}${p.id}${R}  ${WHITE}${p.name}${R}  ${GRAY}${texts.addedPrefix} ${formatJoinedDate(p.created_at)}${R}`,
    );
  }
  return lines;
}

export function formatRecoveryCodesAnsi(codes: string[], warning: string): string[] {
  const border = `${AMBER}${"─".repeat(62)}${R}`;
  const rows: string[] = [border, `  ${AMBER}${B}⚠  ${warning}${R}`, ""];
  for (let i = 0; i < codes.length; i += 2) {
    const left = (codes[i] ?? "").padEnd(22);
    const right = codes[i + 1] ?? "";
    rows.push(`    ${BGREEN}${B}${left}${R}${BGREEN}${B}${right}${R}`);
  }
  rows.push("", border);
  return rows;
}

export function formatXmasTreeAnsi(greeting: string): string[] {
  const G = BGREEN;
  const Y = `${B}${AMBER}`;
  const C = `${B}${BCYAN}`;
  const M = `${B}${MAGENTA}`;
  const RD = `${B}${RED}`;
  return [
    "",
    `               ${Y}★${R}`,
    `              ${G}/${R}${G}\\${R}`,
    `             ${G}/${RD}o${G}\\${R}`,
    `            ${G}/${G}*${C}@${G}*${G}\\${R}`,
    `           ${G}/${M}o${G}*${Y}*${G}*${RD}o${G}\\${R}`,
    `          ${G}/${C}*${G}*${RD}o${G}*${M}@${G}*${C}*${G}\\${R}`,
    `         ${G}/${Y}o${G}*${C}@${G}*${G}*${RD}o${G}*${Y}*${G}o${G}\\${R}`,
    `        ${G}/${M}*${G}*${Y}o${G}*${C}*${G}*${M}o${G}*${RD}@${G}*${G}*${G}\\${R}`,
    `              ${AMBER}|||${R}`,
    `              ${AMBER}|||${R}`,
    "",
    `    ${C}❄${R}  ${WHITE}${B}${greeting}${R}  ${C}❄${R}`,
    "",
  ];
}
