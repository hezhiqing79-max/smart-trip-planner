import type { WeatherLabel } from "./types";

// The UI is in English, so dates are too (not the browser locale).
const LOCALE = "en-GB";

/** yyyy-mm-dd in the browser's local time zone. */
export function isoDate(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function addDays(d: Date, n: number): Date {
  const x = new Date(d);
  x.setDate(x.getDate() + n);
  return x;
}

/** "Thu 3 Dec" from an ISO date, without time-zone shifts. */
export function dayLabel(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(LOCALE, {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

export function longDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: "numeric" });
}

export function timestamp(iso: string): string {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleString(LOCALE, { dateStyle: "medium", timeStyle: "short" });
}

export function minutes(total: number): string {
  const h = Math.floor(total / 60);
  const m = total % 60;
  return h ? `${h} h ${m ? `${m} min` : ""}`.trim() : `${m} min`;
}

export const WEATHER: Record<WeatherLabel, { icon: string; text: string }> = {
  great: { icon: "☀️", text: "Great" },
  fair: { icon: "⛅", text: "Fair" },
  poor: { icon: "🌧️", text: "Poor" },
  unknown: { icon: "❔", text: "Unknown" },
};
