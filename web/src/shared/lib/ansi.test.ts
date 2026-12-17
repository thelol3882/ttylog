import { describe, expect, it } from "vitest";
import { parseAnsi } from "./ansi";
import { extractSubdomain, isCurlUserAgent } from "./host";

describe("ansi and host helpers", () => {
  it("parses ANSI SGR codes into styled segments", () => {
    const segs = parseAnsi("\x1b[1;92m@alex\x1b[0m hello \x1b[36m#ttylog\x1b[0m");
    expect(segs).toEqual([
      { text: "@alex", className: "text-emerald-300 font-semibold" },
      { text: " hello ", className: "" },
      { text: "#ttylog", className: "text-cyan-400" },
    ]);
  });

  it("extracts subdomains safely for localhost and prod domains", () => {
    expect(extractSubdomain("alex.localhost:3000", "localhost")).toBe("alex");
    expect(extractSubdomain("alex.domain.dev", "domain.dev")).toBe("alex");
    expect(extractSubdomain("localhost:3000", "localhost")).toBeNull();
    expect(extractSubdomain("www.domain.dev", "domain.dev")).toBeNull();
    expect(isCurlUserAgent("curl/8.8.0")).toBe(true);
    expect(isCurlUserAgent("Mozilla/5.0")).toBe(false);
  });
});
