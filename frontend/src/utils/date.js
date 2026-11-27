import {
  format,
  addMinutes,
  addDays,
  startOfDay,
  isSameDay,
  isToday,
  isTomorrow,
  parseISO,
} from "date-fns";
import { de } from "date-fns/locale";

export const locale = de;

export function formatDate(d) {
  const date = typeof d === "string" ? parseISO(d) : d;
  return format(date, "yyyy-MM-dd");
}

export function formatTime(d) {
  const date = typeof d === "string" ? parseISO(d) : d;
  return format(date, "HH:mm");
}

export function formatDateTime(d) {
  const date = typeof d === "string" ? parseISO(d) : d;
  return format(date, "dd.MM.yyyy HH:mm", { locale });
}

export function formatDateLong(d) {
  const date = typeof d === "string" ? parseISO(d) : d;
  return format(date, "EEEE, d. MMMM yyyy", { locale });
}

export function toLocalISOString(date) {
  if (typeof date === "string") return date;
  const pad = (n) => String(n).padStart(2, "0");
  const y = date.getFullYear();
  const m = pad(date.getMonth() + 1);
  const d = pad(date.getDate());
  const h = pad(date.getHours());
  const min = pad(date.getMinutes());
  const s = pad(date.getSeconds());
  return `${y}-${m}-${d}T${h}:${min}:${s}`;
}

export function combineDateAndTime(date, timeStr) {
  if (!timeStr || typeof timeStr !== "string") return date;
  const parts = timeStr.split(":");
  const h = parseInt(parts[0], 10) || 0;
  const m = parseInt(parts[1], 10) || 0;
  return new Date(
    date.getFullYear(),
    date.getMonth(),
    date.getDate(),
    h,
    m
  );
}

export function generateTimeSlots(startStr, endStr, intervalMinutes = 30) {
  const slots = [];
  const start = (startStr && String(startStr).slice(0, 5)) || "09:00";
  const end = (endStr && String(endStr).slice(0, 5)) || "18:00";
  let [h, m] = start.split(":").map(Number);
  const [endH, endM] = end.split(":").map(Number);

  while (h < endH || (h === endH && m < endM)) {
    slots.push(
      `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`
    );
    m += intervalMinutes;
    if (m >= 60) {
      h++;
      m = 0;
    }
  }
  return slots;
}

export function addDuration(date, minutes) {
  return addMinutes(date, minutes);
}

/**
 * Weekday convention: 1 = Monday, 7 = Sunday (matches JS getDay() with Sun → 7).
 * Backend may send working_days as:
 * - Array [1,2,3,4,5] (1-indexed, Mon–Fri), or
 * - String "0,1,2,3,4" (0-indexed: 0=Mon … 6=Sun) → we normalize to 1-indexed so Friday (4) → 5.
 * Default when missing: Mon–Fri [1,2,3,4,5].
 */
function normalizeWorkingDays(working_days) {
  const defaultDays = [1, 2, 3, 4, 5]; // Mon–Fri
  if (working_days == null) return defaultDays;
  let arr;
  if (typeof working_days === "string") {
    arr = working_days.split(",").map((s) => parseInt(s.trim(), 10)).filter((n) => !Number.isNaN(n));
  } else if (Array.isArray(working_days)) {
    arr = [...working_days];
  } else {
    return defaultDays;
  }
  if (arr.length === 0) return defaultDays;
  // Backend uses 0=Mon … 6=Sun; we use 1=Mon … 7=Sun. If any value is 0–6, treat as 0-indexed.
  const hasZeroIndexed = arr.some((n) => n >= 0 && n <= 6);
  if (hasZeroIndexed) {
    arr = arr.map((n) => (n === 6 ? 7 : n + 1)); // 0→1, 1→2, …, 5→6, 6→7
  }
  return arr.length ? arr : defaultDays;
}

/** Backend weekday: 0=Mon … 6=Sun. JS getDay(): 0=Sun, 1=Mon, … 6=Sat. */
export function getBackendWeekday(date) {
  const d = typeof date === "string" ? parseISO(date) : date;
  const jsDay = d.getDay();
  return jsDay === 0 ? 6 : jsDay - 1;
}

/** If settings have hours_per_day, return { start, end } for that day or null if closed. Else use work_start/work_end + working_days. */
export function getDayHours(settings, date) {
  if (!settings) return null;
  const d = typeof date === "string" ? parseISO(date) : date;
  const backendDay = getBackendWeekday(d);
  const hpd = settings.hours_per_day;
  if (hpd && typeof hpd === "object" && Object.keys(hpd).length > 0) {
    const day = hpd[String(backendDay)];
    if (day && typeof day === "object" && day.start && day.end) {
      return { start: String(day.start).slice(0, 5), end: String(day.end).slice(0, 5) };
    }
    return null;
  }
  const weekday = d.getDay() === 0 ? 7 : d.getDay();
  const workingDays = normalizeWorkingDays(settings.working_days);
  if (!workingDays.includes(weekday)) return null;
  const start = (settings.work_start && String(settings.work_start).slice(0, 5)) || "09:00";
  const end = (settings.work_end && String(settings.work_end).slice(0, 5)) || "18:00";
  return { start, end };
}

/** Same Gregorian Easter as backend/app/services/vienna_holidays.py. */
function easterSunday(year) {
  const a = year % 19;
  const b = Math.floor(year / 100);
  const c = year % 100;
  const d = Math.floor(b / 4);
  const e = b % 4;
  const f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4);
  const k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7;
  const m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31);
  const day = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(year, month - 1, day);
}

const VIENNA_FIXED_HOLIDAYS = [
  [1, 1, "Neujahr"],
  [1, 6, "Heilige Drei Könige"],
  [5, 1, "Staatsfeiertag"],
  [8, 15, "Mariä Himmelfahrt"],
  [10, 26, "Nationalfeiertag"],
  [11, 1, "Allerheiligen"],
  [12, 8, "Mariä Empfängnis"],
  [12, 25, "Christtag"],
  [12, 26, "Stefanitag"],
];

export function viennaHolidayName(date) {
  const d = typeof date === "string" ? parseISO(date) : date;
  const year = d.getFullYear();
  const month = d.getMonth() + 1;
  const day = d.getDate();
  for (const [m, dd, name] of VIENNA_FIXED_HOLIDAYS) {
    if (month === m && day === dd) return name;
  }
  const easter = easterSunday(year);
  const movable = [
    [addDays(easter, 1), "Ostermontag"],
    [addDays(easter, 39), "Christi Himmelfahrt"],
    [addDays(easter, 50), "Pfingstmontag"],
    [addDays(easter, 60), "Fronleichnam"],
  ];
  for (const [holiday, name] of movable) {
    if (holiday.getFullYear() === year && holiday.getMonth() + 1 === month && holiday.getDate() === day) {
      return name;
    }
  }
  return null;
}

export function blocksForDay(list, dayKey) {
  if (!Array.isArray(list)) return [];
  return list
    .filter((row) => row.block_date === dayKey)
    .sort((a, b) => Number((a.kind || "holiday") !== "holiday") - Number((b.kind || "holiday") !== "holiday"));
}

export function isWorkingDay(date, settings) {
  if (!settings) return true;
  const d = typeof date === "string" ? parseISO(date) : date;
  const dateStr = format(d, "yyyy-MM-dd");
  const blocked = settings.blocked_dates ?? [];
  if (Array.isArray(blocked) && blocked.includes(dateStr)) return false;
  const dismissed = settings.dismissed_official_dates ?? [];
  if (!(Array.isArray(dismissed) && dismissed.includes(dateStr)) && viennaHolidayName(d)) return false;
  const hpd = settings.hours_per_day;
  if (hpd && typeof hpd === "object" && Object.keys(hpd).length > 0) {
    const backendDay = getBackendWeekday(date);
    const day = hpd[String(backendDay)];
    return day != null && typeof day === "object" && day.start && day.end;
  }
  const weekday = d.getDay() === 0 ? 7 : d.getDay(); // 1=Mon … 7=Sun
  const workingDays = normalizeWorkingDays(settings.working_days);
  if (!workingDays.includes(weekday)) return false;
  const daysOff = settings.days_off ?? [];
  return !daysOff.includes(dateStr);
}

export { isToday, isTomorrow, isSameDay, startOfDay, parseISO };
