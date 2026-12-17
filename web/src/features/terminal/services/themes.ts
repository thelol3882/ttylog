export const TERMINAL_THEMES = ["obsidian", "gruvbox", "tokyo", "phosphor"] as const;
export type TerminalTheme = (typeof TERMINAL_THEMES)[number];

const THEME_STORAGE_KEY = "ttylog_theme_v1";

export function isTerminalTheme(value: string): value is TerminalTheme {
  return (TERMINAL_THEMES as readonly string[]).includes(value);
}

export function loadSavedTheme(): TerminalTheme {
  if (typeof window === "undefined") return "obsidian";
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw && isTerminalTheme(raw)) return raw;
  } catch {
    // ignore storage errors
  }
  return "obsidian";
}

export function saveTheme(theme: TerminalTheme): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // ignore storage errors
  }
}
