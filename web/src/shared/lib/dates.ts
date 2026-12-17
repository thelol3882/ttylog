import dayjs from "dayjs";
import utc from "dayjs/plugin/utc";

dayjs.extend(utc);

export function formatPostTime(iso: string): string {
  return dayjs(iso).format("YYYY-MM-DD HH:mm");
}

export function formatJoinedDate(iso: string): string {
  return dayjs(iso).utc().format("YYYY-MM-DD");
}

export function formatClockNow(date: Date = new Date()): string {
  return dayjs(date).format("HH:mm:ss");
}

export function formatEpollTimestamp(iso?: string): string {
  const d = iso ? dayjs(iso) : dayjs();
  return d.format("HH:mm:ss.SSS");
}
