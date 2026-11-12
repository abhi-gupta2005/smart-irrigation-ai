// Display helpers: every value shown in the UI goes through these so units stay consistent.

export function num(value: number | null | undefined, digits = 1, unit = ""): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return `${value.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 })}${unit}`;
}

export function litres(value: number | null | undefined): string {
  if (value === null || value === undefined) return "–";
  if (Math.abs(value) >= 10000) return `${(value / 1000).toLocaleString(undefined, { maximumFractionDigits: 1 })} m³`;
  return `${value.toLocaleString(undefined, { maximumFractionDigits: value < 100 ? 1 : 0 })} L`;
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "–";
  return new Date(value).toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function dateOnly(value: string | null | undefined): string {
  if (!value) return "–";
  return new Date(value).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

export function timeOnly(value: string | null | undefined): string {
  if (!value) return "–";
  return new Date(value).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

/** "11 Nov, 09:55 PM – 11:10 PM", or with both dates when the range crosses midnight. */
export function timeRange(start: string | null | undefined, end: string | null | undefined): string {
  if (!start) return "–";
  if (!end) return dateTime(start);
  const sameDay = new Date(start).toDateString() === new Date(end).toDateString();
  return `${dateTime(start)} – ${sameDay ? timeOnly(end) : dateTime(end)}`;
}

export function ago(value: string | null | undefined): string {
  if (!value) return "never";
  const seconds = Math.max(0, (Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 10) return "just now";
  if (seconds < 60) return `${Math.round(seconds)} s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} d ago`;
}

export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "–";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

export function titleCase(text: string | null | undefined): string {
  if (!text) return "–";
  return text.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export const SOIL_TYPES = ["sand", "loamy_sand", "sandy_loam", "loam", "silt_loam", "clay_loam", "silty_clay", "clay"];
export const GROWTH_STAGES = ["initial", "development", "mid_season", "late_season"];
export const MODE_LABELS: Record<string, string> = { manual: "Manual", scheduled: "Scheduled", ai_auto: "AI-assisted" };
export const HEALTH_LABELS: Record<string, string> = {
  unknown: "Not assessable", no_visible_issues: "No visible issues", needs_attention: "Needs attention",
  possible_concern: "Possible concern",
};
export const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
