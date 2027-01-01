const BEIJING_TIME_ZONE = "Asia/Shanghai";

function hourParts(date: Date): Intl.DateTimeFormatPart[] {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: BEIJING_TIME_ZONE,
    hour: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
}

function minuteParts(date: Date): Intl.DateTimeFormatPart[] {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: BEIJING_TIME_ZONE,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
}

function numericPart(parts: Intl.DateTimeFormatPart[], type: Intl.DateTimeFormatPartTypes): number {
  return Number(parts.find((part) => part.type === type)?.value ?? "0");
}

export function beijingHour(date: Date): number {
  return numericPart(hourParts(date), "hour") % 24;
}

export function beijingMinutes(date: Date): number {
  const parts = minuteParts(date);
  return (numericPart(parts, "hour") % 24) * 60 + numericPart(parts, "minute");
}

export function beijingGreeting(date: Date): string {
  const hour = beijingHour(date);
  // 凌晨 0–4 点按“晚上好”处理（仍属于夜晚），5 点后才算上午。
  if (hour < 5) return "晚上好";
  if (hour < 11) return "上午好";
  if (hour < 14) return "下午好";
  if (hour < 18) return "傍晚好";
  return "晚上好";
}

export function formatBeijingTodayText(date: Date): string {
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: BEIJING_TIME_ZONE,
    month: "long",
    day: "numeric",
    weekday: "long",
  }).format(date);
}

export function beijingDateKey(date: Date): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: BEIJING_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const year = parts.find((part) => part.type === "year")?.value ?? "0000";
  const month = parts.find((part) => part.type === "month")?.value ?? "00";
  const day = parts.find((part) => part.type === "day")?.value ?? "00";
  return `${year}-${month}-${day}`;
}

export function formatBeijingClock(date: Date): string {
  const parts = minuteParts(date);
  const hour = String(numericPart(parts, "hour") % 24).padStart(2, "0");
  const minute = String(numericPart(parts, "minute")).padStart(2, "0");
  return `${hour}:${minute}`;
}

/** 助手回复时间：当天显示 HH:mm，跨天显示 MM-DD HH:mm，跨年显示 YYYY-MM-DD HH:mm。 */
export function formatBeijingReplyTime(iso: string, now: Date = new Date()): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const clock = formatBeijingClock(date);
  const dayKey = beijingDateKey(date);
  const nowKey = beijingDateKey(now);
  if (dayKey === nowKey) return clock;
  if (dayKey.slice(0, 4) === nowKey.slice(0, 4)) return `${dayKey.slice(5)} ${clock}`;
  return `${dayKey} ${clock}`;
}
