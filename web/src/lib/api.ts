import { isEn } from "./i18n";
// Tiny API client. Session is an httpOnly cookie, so nothing secret lives in JS.

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = opts;
  let res: Response;
  try {
    res = await fetch(path, {
      credentials: "same-origin",
      ...rest,
      headers: json !== undefined ? { "Content-Type": "application/json", ...headers } : headers,
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    });
  } catch {
    throw new ApiError(0, "इंटरनेट नहीं है · No connection");
  }
  if (res.status === 401 && !path.startsWith("/api/auth/login")) {
    location.href = "/login/?next=" + encodeURIComponent(location.pathname + location.search);
    throw new ApiError(401, "Please log in");
  }
  const body = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) {
    const d = body?.detail;
    throw new ApiError(res.status, typeof d === "string" ? d : "कुछ गड़बड़ हुई · Something went wrong");
  }
  return body as T;
}

export type Me = {
  id: number; name: string; role: "admin" | "sdo" | "clerk"; username: string;
  office: { id: number; name: string; name_hi: string | null; code: string; kind: string };
  office_ids: number[];
};

export type Letter = {
  id: number; office_id: number; case_no: string | null; state: "queued" | "reading" | "ready" | "needs_text" | "failed";
  status: "Open" | "In Progress" | "Resolved"; priority: "High" | "Medium" | "Low";
  category: string | null; icon: string; department: string | null; block: string | null;
  village: string | null; complainant_name: string | null; summary_en: string | null;
  needs_review: boolean; received_at: string; due_on: string | null; days_left: number | null;
  has_image: boolean; erased: boolean; error: string | null; source: string;
  transcription?: string | null; complainant_phone?: string | null; letter_date?: string | null;
  ocr_confidence?: number | null; sort_confidence?: number | null;
  category_info?: { jurisdiction: string; central_schemes: string[]; bihar_schemes: string[]; sla_days: number } | null;
  features?: Record<string, boolean>;
  translation?: { lang: "hi" | "en"; text: string; complete: boolean } | null;
  escalation?: { reason: string | null; at: string } | null;
  consent?: "given" | "withdrawn" | null;
  history?: { field: string; old: string | null; new: string | null; at: string }[];
};

let mePromise: Promise<Me> | null = null;
export const getMe = () => (mePromise ??= api<Me>("/api/auth/me"));

export const esc = (s: unknown) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

// Category names are "English / Hindi-in-Latin"; show the Hindi word big.
export const CATEGORIES = ["Water / Jal", "Roads / Sadak", "Ration / PDS", "Land / Bhumi", "Health / Swasthya", "Electricity / Bijli", "Education / Shiksha", "MGNREGA / Rozgar", "Pension / Samajik Suraksha", "Other / Anya"];
const HI: Record<string, string> = {
  "Water / Jal": "पानी", "Roads / Sadak": "सड़क", "Ration / PDS": "राशन", "Land / Bhumi": "ज़मीन",
  "Health / Swasthya": "स्वास्थ्य", "Electricity / Bijli": "बिजली", "Education / Shiksha": "शिक्षा",
  "MGNREGA / Rozgar": "मनरेगा", "Pension / Samajik Suraksha": "पेंशन", "Other / Anya": "अन्य",
};
export const catHi = (c: string | null) => (c ? (isEn ? c.split("/")[0].trim() : HI[c] ?? c) : "—");
export const catEn = (c: string | null) => (c && !isEn ? c.split("/")[0].trim() : "");

export function deadlineChip(l: Letter): string {
  if (l.status === "Resolved") return `<span class="chip bg-leaf/15 text-leaf">✓ निपटाया</span>`;
  if (l.days_left === null) return "";
  const d = l.days_left;
  if (d < 0) return `<span class="chip bg-madder text-[#FFF8EA]">${-d} दिन देर · ${-d}d late</span>`;
  if (d === 0) return `<span class="chip bg-terracotta text-[#FFF8EA]">आज · today</span>`;
  if (d <= 3) return `<span class="chip bg-terracotta/15 text-madder">${d} दिन बाकी</span>`;
  return `<span class="chip bg-ink/5 text-ink-dim">${d} दिन बाकी</span>`;
}

export function toast(msg: string, kind: "ok" | "err" = "ok") {
  const el = document.createElement("div");
  el.role = "status";
  el.className = `fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-xl px-5 py-3 font-semibold shadow-lg animate-rise ${
    kind === "ok" ? "bg-ink text-parchment" : "bg-madder text-[#FFF8EA]"}`;
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

export const fmtDate = (s: string | null) =>
  s ? new Date(s.length <= 10 ? s : s + "Z").toLocaleDateString(isEn ? "en-IN" : "hi-IN", { day: "numeric", month: "short" }) : "—";
