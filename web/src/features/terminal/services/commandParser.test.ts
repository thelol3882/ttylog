import { describe, expect, it } from "vitest";
import {
  completeInput,
  parseCommand,
  redactHistoryCommand,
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

  it("parses feed flags cleanly", () => {
    expect(parseCommand("feed --tag rust --limit 15")).toEqual({
      type: "feed",
      tag: "rust",
      author: undefined,
      limit: 15,
    });
    expect(parseCommand("feed #fastapi @alex")).toEqual({
      type: "feed",
      tag: "fastapi",
      author: "alex",
      limit: 20,
    });
  });

  it("parses reply and thread with or without # prefix", () => {
    expect(parseCommand('reply #42 "nice stack"')).toEqual({
      type: "reply",
      postId: 42,
      body: "nice stack",
    });
    expect(parseCommand("thread #2")).toEqual({
      type: "thread",
      postId: 2,
    });
  });

  it("redacts passwords in login and register history", () => {
    expect(redactHistoryCommand("login alex MySecret123")).toBe("login alex ********");
    expect(redactHistoryCommand("register bob SuperPass!99")).toBe("register bob ********");
    expect(redactHistoryCommand('post "hello"')).toBe('post "hello"');
  });

  it("autocompletes commands, flags, and known nicks", () => {
    expect(completeInput("wh", ["alex", "bob"]).completed).toBe("whois ");
    expect(completeInput("whois al", ["alex", "bob"]).completed).toBe("whois alex");
    expect(completeInput("follow @bo", ["alex", "bob"]).completed).toBe("follow @bob");
    expect(completeInput("events --w", []).completed).toBe("events --watch");
  });
});
