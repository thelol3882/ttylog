export const COMMAND_NAMES = [
  "help",
  "register",
  "login",
  "logout",
  "post",
  "feed",
  "reply",
  "thread",
  "follow",
  "unfollow",
  "whois",
  "bio",
  "live",
  "events",
  "ack",
  "lang",
  "clear",
] as const;

export type CommandName = (typeof COMMAND_NAMES)[number];

export type ParsedCommand =
  | { type: "empty" }
  | { type: "help" }
  | { type: "clear" }
  | { type: "logout" }
  | { type: "live" }
  | { type: "ack" }
  | { type: "register"; nick?: string; password?: string; bio?: string }
  | { type: "login"; nick?: string; password?: string }
  | { type: "post"; body: string }
  | { type: "feed"; tag?: string; author?: string; limit: number }
  | { type: "reply"; postId: number; body: string }
  | { type: "thread"; postId: number }
  | { type: "follow"; nick: string }
  | { type: "unfollow"; nick: string }
  | { type: "whois"; nick?: string }
  | { type: "bio"; bio: string }
  | { type: "events"; watch: boolean }
  | { type: "lang"; locale?: string }
  | { type: "error"; message: string }
  | { type: "unknown"; raw: string };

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

export function parseCommand(raw: string): ParsedCommand {
  const trimmed = raw.trim();
  if (!trimmed) return { type: "empty" };

  const tokens = tokenizeCommand(trimmed);
  if (tokens.length === 0) return { type: "empty" };

  const cmd = tokens[0]!.toLowerCase();
  const args = tokens.slice(1);

  switch (cmd) {
    case "help":
    case "man":
    case "?":
      return { type: "help" };
    case "clear":
    case "cls":
      return { type: "clear" };
    case "logout":
    case "exit":
      return { type: "logout" };
    case "live":
      return { type: "live" };
    case "ack":
      return { type: "ack" };
    case "register":
      return {
        type: "register",
        nick: args[0],
        password: args[1],
        bio: args.slice(2).join(" ") || undefined,
      };
    case "login":
      return {
        type: "login",
        nick: args[0],
        password: args[1],
      };
    case "post": {
      const body = args.join(" ").trim();
      if (!body) return { type: "error", message: 'Usage: post "<text>"' };
      return { type: "post", body };
    }
    case "reply": {
      const rawId = (args[0] ?? "").replace(/^#/, "");
      const postId = Number.parseInt(rawId, 10);
      const body = args.slice(1).join(" ").trim();
      if (!Number.isFinite(postId) || postId <= 0 || !body) {
        return { type: "error", message: 'Usage: reply <post_id> "<text>"' };
      }
      return { type: "reply", postId, body };
    }
    case "thread":
    case "show": {
      const rawId = (args[0] ?? "").replace(/^#/, "");
      const postId = Number.parseInt(rawId, 10);
      if (!Number.isFinite(postId) || postId <= 0) {
        return { type: "error", message: "Usage: thread <post_id>" };
      }
      return { type: "thread", postId };
    }
    case "feed": {
      let tag: string | undefined;
      let author: string | undefined;
      let limit = 20;
      for (let i = 0; i < args.length; i++) {
        const a = args[i]!;
        if ((a === "--tag" || a === "-t") && args[i + 1]) {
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
      return { type: "feed", tag, author, limit };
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

  // Completing the command name itself.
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

  if (cmd === "feed" && currentArg.startsWith("-")) {
    const flags = ["--tag", "--limit", "--author"];
    const matches = flags.filter((f) => f.startsWith(currentArg));
    if (matches.length === 1) {
      const head = parts.slice(0, -1).join(" ");
      return { completed: `${head} ${matches[0]} `, candidates: matches };
    }
    return { completed: input, candidates: matches };
  }

  if (cmd === "events" && currentArg.startsWith("-")) {
    const flags = ["--watch"];
    const matches = flags.filter((f) => f.startsWith(currentArg));
    if (matches.length === 1) {
      const head = parts.slice(0, -1).join(" ");
      return { completed: `${head} ${matches[0]}`, candidates: matches };
    }
    return { completed: input, candidates: matches };
  }

  if (cmd === "whois" || cmd === "follow" || cmd === "unfollow") {
    const hasAt = currentArg.startsWith("@");
    const prefix = currentArg.replace(/^@/, "").toLowerCase();
    const matches = knownNicks.filter((n) => n.toLowerCase().startsWith(prefix));
    if (matches.length === 1) {
      const head = trailingSpace ? trimmedStart.trimEnd() : parts.slice(0, -1).join(" ");
      const value = hasAt ? `@${matches[0]}` : matches[0]!;
      return { completed: `${head} ${value}`, candidates: matches };
    }
    return { completed: input, candidates: matches };
  }

  return { completed: input, candidates: [] };
}
