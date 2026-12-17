export const COMMAND_NAMES = [
  "help",
  "man",
  "register",
  "login",
  "logout",
  "post",
  "feed",
  "more",
  "grep",
  "reply",
  "thread",
  "edit",
  "rm",
  "like",
  "unlike",
  "tags",
  "follow",
  "unfollow",
  "whois",
  "who",
  "bio",
  "live",
  "events",
  "ack",
  "mfa",
  "passkey",
  "sessions",
  "theme",
  "snow",
  "tree",
  "lang",
  "clear",
] as const;

export type CommandName = (typeof COMMAND_NAMES)[number];

export type ParsedCommand =
  | { type: "empty" }
  | { type: "help" }
  | { type: "man"; command?: string }
  | { type: "clear" }
  | { type: "logout" }
  | { type: "live" }
  | { type: "more" }
  | { type: "ack" }
  | { type: "who" }
  | { type: "register"; nick?: string; password?: string; bio?: string }
  | { type: "login"; nick?: string; password?: string; passkey?: boolean }
  | { type: "post"; body: string }
  | { type: "edit"; postId: number; body: string }
  | { type: "rm"; postId: number }
  | { type: "like"; postId: number }
  | { type: "unlike"; postId: number }
  | { type: "feed"; tag?: string; author?: string; following: boolean; limit: number }
  | { type: "grep"; query: string; limit: number }
  | { type: "reply"; postId: number; body: string }
  | { type: "thread"; postId: number }
  | { type: "tags"; hours: number }
  | { type: "follow"; nick: string }
  | { type: "unfollow"; nick: string }
  | { type: "whois"; nick?: string }
  | { type: "bio"; bio: string }
  | { type: "events"; watch: boolean }
  | { type: "mfa"; action: "status" | "enable" | "disable" | "codes" }
  | { type: "passkey"; action: "list" | "add" | "rm" | "login"; arg?: string }
  | { type: "sessions"; action: "list" | "revoke"; id?: string }
  | { type: "theme"; name?: string }
  | { type: "snow"; mode?: "on" | "off" }
  | { type: "tree" }
  | { type: "lang"; locale?: string }
  | { type: "error"; message: string }
  | { type: "unknown"; raw: string };

export interface CommandPipeline {
  command: string;
  pipeGrep: string | null;
}

/** Splits `cmd1 && cmd2` while ignoring `&&` inside quotes. */
export function splitChainedCommands(input: string): string[] {
  const parts: string[] = [];
  let current = "";
  let quote: '"' | "'" | null = null;
  let escaping = false;

  for (let i = 0; i < input.length; i++) {
    const ch = input[i]!;
    if (escaping) {
      current += ch;
      escaping = false;
      continue;
    }
    if (ch === "\\" && quote !== "'") {
      current += ch;
      escaping = true;
      continue;
    }
    if (quote) {
      if (ch === quote) quote = null;
      current += ch;
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      current += ch;
      continue;
    }
    if (ch === "&" && input[i + 1] === "&") {
      if (current.trim()) parts.push(current.trim());
      current = "";
      i++;
      continue;
    }
    current += ch;
  }
  if (current.trim()) parts.push(current.trim());
  return parts;
}

/** Splits an optional trailing `| grep <pattern>` pipe filter outside quotes. */
export function splitPipeGrep(input: string): CommandPipeline {
  let quote: '"' | "'" | null = null;
  let escaping = false;
  let pipeIndex = -1;

  for (let i = 0; i < input.length; i++) {
    const ch = input[i]!;
    if (escaping) {
      escaping = false;
      continue;
    }
    if (ch === "\\" && quote !== "'") {
      escaping = true;
      continue;
    }
    if (quote) {
      if (ch === quote) quote = null;
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }
    if (ch === "|") {
      pipeIndex = i;
      break;
    }
  }

  if (pipeIndex === -1) return { command: input.trim(), pipeGrep: null };

  const left = input.slice(0, pipeIndex).trim();
  const right = input.slice(pipeIndex + 1).trim();
  const rightTokens = tokenizeCommand(right);
  if (rightTokens[0]?.toLowerCase() === "grep" && rightTokens.length >= 2) {
    return { command: left, pipeGrep: rightTokens.slice(1).join(" ") };
  }
  return { command: left, pipeGrep: right || null };
}

export function tokenizeCommand(input: string): string[] {
  const tokens: string[] = [];
  let current = "";
  let quote: '"' | "'" | null = null;
  let escaping = false;

  for (let i = 0; i < input.length; i++) {
    const ch = input[i]!;
    if (escaping) {
      current += ch;
      escaping = false;
      continue;
    }
    if (ch === "\\" && quote !== "'") {
      escaping = true;
      continue;
    }
    if (quote) {
      if (ch === quote) {
        quote = null;
      } else {
        current += ch;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }
    if (/\s/.test(ch)) {
      if (current.length > 0) {
        tokens.push(current);
        current = "";
      }
      continue;
    }
    current += ch;
  }

  if (escaping) current += "\\";
  if (current.length > 0) tokens.push(current);
  return tokens;
}

function parseSeqId(raw: string | undefined): number | null {
  const cleaned = (raw ?? "").replace(/^#/, "");
  const n = Number.parseInt(cleaned, 10);
  return Number.isFinite(n) && n > 0 ? n : null;
}

export function parseCommand(raw: string): ParsedCommand {
  const trimmed = raw.trim();
  if (!trimmed) return { type: "empty" };

  const tokens = tokenizeCommand(trimmed);
  if (tokens.length === 0) return { type: "empty" };

  const cmd = tokens[0]!.toLowerCase();
  const args = tokens.slice(1);

  switch (cmd) {
    case "help":
    case "?":
      return { type: "help" };
    case "man":
      return { type: "man", command: args[0]?.toLowerCase() };
    case "clear":
    case "cls":
      return { type: "clear" };
    case "logout":
    case "exit":
      return { type: "logout" };
    case "live":
      return { type: "live" };
    case "more":
      return { type: "more" };
    case "ack":
      return { type: "ack" };
    case "who":
    case "finger":
      return { type: "who" };
    case "register":
      return {
        type: "register",
        nick: args[0],
        password: args[1],
        bio: args.slice(2).join(" ") || undefined,
      };
    case "login": {
      if (args.includes("--passkey") || args.includes("-p")) {
        return { type: "login", passkey: true };
      }
      return {
        type: "login",
        nick: args[0],
        password: args[1],
      };
    }
    case "post": {
      const body = args.join(" ").trim();
      if (!body) return { type: "error", message: 'Usage: post "<text>"' };
      return { type: "post", body };
    }
    case "edit": {
      const postId = parseSeqId(args[0]);
      const body = args.slice(1).join(" ").trim();
      if (!postId || !body) return { type: "error", message: 'Usage: edit <post_id> "<text>"' };
      return { type: "edit", postId, body };
    }
    case "rm":
    case "del":
    case "delete": {
      const postId = parseSeqId(args[0]);
      if (!postId) return { type: "error", message: "Usage: rm <post_id>" };
      return { type: "rm", postId };
    }
    case "like":
    case "+1": {
      const postId = parseSeqId(args[0]);
      if (!postId) return { type: "error", message: "Usage: like <post_id>" };
      return { type: "like", postId };
    }
    case "unlike": {
      const postId = parseSeqId(args[0]);
      if (!postId) return { type: "error", message: "Usage: unlike <post_id>" };
      return { type: "unlike", postId };
    }
    case "reply": {
      const postId = parseSeqId(args[0]);
      const body = args.slice(1).join(" ").trim();
      if (!postId || !body) {
        return { type: "error", message: 'Usage: reply <post_id> "<text>"' };
      }
      return { type: "reply", postId, body };
    }
    case "thread":
    case "show":
    case "cat": {
      const postId = parseSeqId(args[0]);
      if (!postId) return { type: "error", message: "Usage: thread <post_id>" };
      return { type: "thread", postId };
    }
    case "feed": {
      let tag: string | undefined;
      let author: string | undefined;
      let following = false;
      let limit = 20;
      for (let i = 0; i < args.length; i++) {
        const a = args[i]!;
        if (a === "--following" || a === "-f") {
          following = true;
        } else if ((a === "--tag" || a === "-t") && args[i + 1]) {
          tag = args[i + 1]!.replace(/^#/, "");
          i++;
        } else if (a.startsWith("--tag=")) {
          tag = a.slice(6).replace(/^#/, "");
        } else if ((a === "--author" || a === "--user" || a === "-u") && args[i + 1]) {
          author = args[i + 1]!.replace(/^@/, "");
          i++;
        } else if ((a === "--limit" || a === "-n") && args[i + 1]) {
          const parsed = Number.parseInt(args[i + 1]!, 10);
          if (Number.isFinite(parsed) && parsed > 0) limit = Math.min(parsed, 100);
          i++;
        } else if (a.startsWith("--limit=")) {
          const parsed = Number.parseInt(a.slice(8), 10);
          if (Number.isFinite(parsed) && parsed > 0) limit = Math.min(parsed, 100);
        } else if (a.startsWith("#")) {
          tag = a.slice(1);
        } else if (a.startsWith("@")) {
          author = a.slice(1);
        }
      }
      return { type: "feed", tag, author, following, limit };
    }
    case "grep":
    case "search": {
      const query = args.join(" ").trim();
      if (!query) return { type: "error", message: "Usage: grep <query>" };
      return { type: "grep", query, limit: 25 };
    }
    case "tags": {
      let hours = 24;
      if (args[0] === "--all") hours = 0;
      else if (args[0] === "--hours" && args[1]) {
        const n = Number.parseInt(args[1], 10);
        if (Number.isFinite(n) && n >= 0) hours = n;
      }
      return { type: "tags", hours };
    }
    case "follow": {
      const nick = (args[0] ?? "").replace(/^@/, "").trim();
      if (!nick) return { type: "error", message: "Usage: follow <nick>" };
      return { type: "follow", nick };
    }
    case "unfollow": {
      const nick = (args[0] ?? "").replace(/^@/, "").trim();
      if (!nick) return { type: "error", message: "Usage: unfollow <nick>" };
      return { type: "unfollow", nick };
    }
    case "whois": {
      const nick = args[0] ? args[0].replace(/^@/, "").trim() : undefined;
      return { type: "whois", nick };
    }
    case "bio": {
      const bio = args.join(" ").trim();
      return { type: "bio", bio };
    }
    case "events": {
      const watch = args.includes("--watch") || args.includes("-w");
      return { type: "events", watch };
    }
    case "mfa": {
      const sub = (args[0] ?? "status").toLowerCase();
      if (sub === "status" || sub === "enable" || sub === "disable" || sub === "codes") {
        return { type: "mfa", action: sub };
      }
      return { type: "error", message: "Usage: mfa [status|enable|disable|codes]" };
    }
    case "passkey":
    case "passkeys": {
      const sub = (args[0] ?? "list").toLowerCase();
      if (sub === "list" || sub === "add" || sub === "rm" || sub === "login") {
        return { type: "passkey", action: sub, arg: args.slice(1).join(" ") || undefined };
      }
      return { type: "error", message: "Usage: passkey [list|add [name]|rm <id>|login]" };
    }
    case "sessions": {
      const sub = (args[0] ?? "list").toLowerCase();
      if (sub === "list") return { type: "sessions", action: "list" };
      if (sub === "revoke" && args[1]) {
        return { type: "sessions", action: "revoke", id: args[1] };
      }
      return { type: "error", message: "Usage: sessions [list|revoke <id>]" };
    }
    case "theme":
      return { type: "theme", name: args[0]?.toLowerCase() };
    case "snow": {
      const m = args[0]?.toLowerCase();
      if (!m) return { type: "snow" };
      if (m === "on" || m === "off") return { type: "snow", mode: m };
      return { type: "error", message: "Usage: snow [on|off]" };
    }
    case "tree":
    case "xmas":
    case "newyear":
      return { type: "tree" };
    case "lang":
      return { type: "lang", locale: args[0]?.toLowerCase() };
    default:
      return { type: "unknown", raw: cmd };
  }
}

export function redactHistoryCommand(raw: string): string {
  const tokens = tokenizeCommand(raw.trim());
  if (tokens.length >= 3) {
    const cmd = tokens[0]!.toLowerCase();
    if (cmd === "login" || cmd === "register") {
      return `${cmd} ${tokens[1]} ********`;
    }
  }
  return raw.trim();
}

export interface CompletionResult {
  completed: string;
  candidates: string[];
}

export function completeInput(input: string, knownNicks: string[]): CompletionResult {
  const trimmedStart = input.trimStart();
  if (!trimmedStart) {
    return { completed: input, candidates: [...COMMAND_NAMES] };
  }

  const parts = trimmedStart.split(/\s+/);
  const trailingSpace = /\s$/.test(input);

  if (parts.length === 1 && !trailingSpace) {
    const prefix = parts[0]!.toLowerCase();
    const matches = COMMAND_NAMES.filter((c) => c.startsWith(prefix));
    if (matches.length === 1) {
      return { completed: `${matches[0]} `, candidates: matches };
    }
    return { completed: input, candidates: matches };
  }

  const cmd = parts[0]!.toLowerCase();
  const currentArg = trailingSpace ? "" : (parts[parts.length - 1] ?? "");
  const head = trailingSpace ? trimmedStart.trimEnd() : parts.slice(0, -1).join(" ");

  const completeFrom = (options: readonly string[], spaceAfter = false): CompletionResult => {
    const matches = options.filter((o) => o.startsWith(currentArg.toLowerCase()));
    if (matches.length === 1) {
      return { completed: `${head} ${matches[0]}${spaceAfter ? " " : ""}`, candidates: matches };
    }
    return { completed: input, candidates: matches };
  };

  if (cmd === "feed" && currentArg.startsWith("-")) {
    return completeFrom(["--following", "--tag", "--limit", "--author"], true);
  }
  if (cmd === "login" && currentArg.startsWith("-")) {
    return completeFrom(["--passkey"]);
  }
  if (cmd === "events" && currentArg.startsWith("-")) {
    return completeFrom(["--watch"]);
  }
  if (cmd === "theme") {
    return completeFrom(["obsidian", "gruvbox", "tokyo", "phosphor"]);
  }
  if (cmd === "snow") {
    return completeFrom(["on", "off"]);
  }
  if (cmd === "mfa") {
    return completeFrom(["status", "enable", "disable", "codes"]);
  }
  if (cmd === "passkey") {
    return completeFrom(["list", "add", "rm", "login"]);
  }
  if (cmd === "sessions") {
    return completeFrom(["list", "revoke"]);
  }
  if (cmd === "man") {
    return completeFrom(COMMAND_NAMES);
  }
  if (cmd === "whois" || cmd === "follow" || cmd === "unfollow") {
    const hasAt = currentArg.startsWith("@");
    const prefix = currentArg.replace(/^@/, "").toLowerCase();
    const matches = knownNicks.filter((n) => n.toLowerCase().startsWith(prefix));
    if (matches.length === 1) {
      const value = hasAt ? `@${matches[0]}` : matches[0]!;
      return { completed: `${head} ${value}`, candidates: matches };
    }
    return { completed: input, candidates: matches };
  }

  return { completed: input, candidates: [] };
}
