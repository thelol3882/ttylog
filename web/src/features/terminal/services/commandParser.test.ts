import { describe, expect, it } from "vitest";
import {
  completeInput,
  parseCommand,
  redactHistoryCommand,
  splitChainedCommands,
  splitPipeGrep,
  tokenizeCommand,
} from "./commandParser";

describe("commandParser", () => {
  it("tokenizes quoted strings and escapes", () => {
    expect(tokenizeCommand('post "hello #ttylog @alex"')).toEqual([
      "post",
      "hello #ttylog @alex",
    ]);
    expect(tokenizeCommand(`reply 42 "say \\"hi\\""`)).toEqual(["reply", "42", 'say "hi"']);
  });

  it("splits && chains and | grep pipes while respecting quotes", () => {
    expect(splitChainedCommands('whois demo && feed --author demo')).toEqual([
      "whois demo",
      "feed --author demo",
    ]);
    expect(splitChainedCommands('post "a && b"')).toEqual(['post "a && b"']);
    expect(splitPipeGrep("feed --limit 50 | grep fastapi")).toEqual({
      command: "feed --limit 50",
      pipeGrep: "fastapi",
    });
  });

  it("parses feed flags cleanly", () => {
    expect(parseCommand("feed --following --tag rust --limit 15")).toEqual({
      type: "feed",
      tag: "rust",
      author: undefined,
      following: true,
      limit: 15,
    });
    expect(parseCommand("feed #fastapi @alex")).toEqual({
      type: "feed",
      tag: "fastapi",
      author: "alex",
      following: false,
      limit: 20,
    });
  });

  it("parses reply, thread, edit, rm, like, mfa, passkey, and theme", () => {
    expect(parseCommand('reply #42 "nice stack"')).toEqual({
      type: "reply",
      postId: 42,
      body: "nice stack",
    });
    expect(parseCommand("thread #2")).toEqual({ type: "thread", postId: 2 });
    expect(parseCommand('edit 5 "updated"')).toEqual({ type: "edit", postId: 5, body: "updated" });
    expect(parseCommand("rm #5")).toEqual({ type: "rm", postId: 5 });
    expect(parseCommand("like 3")).toEqual({ type: "like", postId: 3 });
    expect(parseCommand("mfa enable")).toEqual({ type: "mfa", action: "enable" });
    expect(parseCommand("login --passkey")).toEqual({ type: "login", passkey: true });
    expect(parseCommand("theme gruvbox")).toEqual({ type: "theme", name: "gruvbox" });
  });

  it("redacts passwords in login and register history", () => {
    expect(redactHistoryCommand("login alex MySecret123")).toBe("login alex ********");
    expect(redactHistoryCommand("register bob SuperPass!99")).toBe("register bob ********");
    expect(redactHistoryCommand('post "hello"')).toBe('post "hello"');
  });

  it("autocompletes commands, flags, subcommands, and known nicks", () => {
    expect(completeInput("wh", ["alex", "bob"]).candidates).toContain("whois");
    expect(completeInput("whois al", ["alex", "bob"]).completed).toBe("whois alex");
    expect(completeInput("follow @bo", ["alex", "bob"]).completed).toBe("follow @bob");
    expect(completeInput("events --w", []).completed).toBe("events --watch");
    expect(completeInput("theme gr", []).completed).toBe("theme gruvbox");
    expect(completeInput("mfa en", []).completed).toBe("mfa enable");
  });
});
