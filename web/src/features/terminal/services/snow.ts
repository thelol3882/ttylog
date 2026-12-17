const SNOW_STORAGE_KEY = "ttylog_snow_v1";

function isWinterSeason(): boolean {
  const month = new Date().getMonth(); // 0 = Jan, 11 = Dec
  return month === 11 || month === 0;
}

export function loadSavedSnowEnabled(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const raw = window.localStorage.getItem(SNOW_STORAGE_KEY);
    if (raw === "1" || raw === "true") return true;
    if (raw === "0" || raw === "false") return false;
  } catch {
    // ignore storage errors
  }
  return isWinterSeason();
}

export function saveSnowEnabled(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(SNOW_STORAGE_KEY, enabled ? "1" : "0");
  } catch {
    // ignore storage errors
  }
}
