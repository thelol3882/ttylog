export interface AnsiSegment {
  text: string;
  className: string;
}

const FG_COLOR_MAP: Record<number, string> = {
  30: "text-zinc-500",
  31: "text-rose-400",
  32: "text-emerald-400",
  33: "text-amber-300",
  34: "text-sky-400",
  35: "text-fuchsia-400",
  36: "text-cyan-400",
  37: "text-zinc-200",
  90: "text-zinc-500",
  91: "text-rose-300",
  92: "text-emerald-300",
  93: "text-amber-200",
  94: "text-sky-300",
  95: "text-fuchsia-300",
  96: "text-cyan-300",
  97: "text-zinc-100",
};

const ANSI_SGR_RE = /\x1b\[([0-9;]*)m/g;

export function parseAnsi(input: string): AnsiSegment[] {
  const segments: AnsiSegment[] = [];
  let lastIndex = 0;
  let bold = false;
  let dim = false;
  let italic = false;
  let underline = false;
  let colorClass = "";

  const currentClass = () => {
    const classes: string[] = [];
    if (colorClass) classes.push(colorClass);
    if (bold) classes.push("font-semibold");
    if (dim) classes.push("opacity-60");
    if (italic) classes.push("italic");
    if (underline) classes.push("underline decoration-zinc-600 underline-offset-2");
    return classes.join(" ");
  };

  for (const match of input.matchAll(ANSI_SGR_RE)) {
    const index = match.index ?? 0;
    if (index > lastIndex) {
      segments.push({
        text: input.slice(lastIndex, index),
        className: currentClass(),
      });
    }
    const rawCodes = match[1] ?? "";
    const codes = rawCodes === "" ? [0] : rawCodes.split(";").map((c) => Number.parseInt(c, 10));
    for (const code of codes) {
      if (code === 0 || Number.isNaN(code)) {
        bold = false;
        dim = false;
        italic = false;
        underline = false;
        colorClass = "";
      } else if (code === 1) {
        bold = true;
      } else if (code === 2) {
        dim = true;
      } else if (code === 3) {
        italic = true;
      } else if (code === 4) {
        underline = true;
      } else if (code === 22) {
        bold = false;
        dim = false;
      } else if (code === 39) {
        colorClass = "";
      } else if (FG_COLOR_MAP[code]) {
        colorClass = FG_COLOR_MAP[code];
      }
    }
    lastIndex = index + match[0].length;
  }

  if (lastIndex < input.length) {
    segments.push({
      text: input.slice(lastIndex),
      className: currentClass(),
    });
  }

  return segments.length > 0 ? segments : [{ text: input, className: "" }];
}
