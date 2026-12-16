import { catEn, catHi, deadlineChip, esc, fmtDate, type Letter } from "./api";

const STATE_BADGE: Record<string, string> = {
  queued: `<span class="chip bg-indigo/10 text-indigo"><span class="spinner"></span> पढ़ रहे हैं…</span>`,
  reading: `<span class="chip bg-indigo/10 text-indigo"><span class="spinner"></span> पढ़ रहे हैं…</span>`,
  needs_text: `<span class="chip bg-saffron/25 text-madder">👆 विभाग चुनें</span>`,
  failed: `<span class="chip bg-saffron/25 text-madder">👆 विभाग चुनें</span>`,
};

export function letterRow(l: Letter, opts: { fresh?: boolean } = {}): string {
  const ready = l.state === "ready";
  const title = ready
    ? `${esc(catHi(l.category))} ${catEn(l.category) ? `<span class="font-normal text-ink-mute">· ${esc(catEn(l.category))}</span>` : ""}`
    : `नया पत्र <span class="font-normal text-ink-mute">· New letter</span>`;
  const where = [l.village, l.block].filter(Boolean).map(esc).join(", ");
  const sub = l.summary_en ? esc(l.summary_en) : where || (ready ? esc(l.department ?? "") : "फ़ोन से आया · from phone");
  return `
  <a href="/case/?id=${l.id}" data-id="${l.id}"
     class="group flex items-center gap-4 rounded-xl px-3 py-3 transition-colors hover:bg-paper-2 ${opts.fresh ? "animate-arrive" : ""}">
    <span class="grid size-12 shrink-0 place-items-center rounded-xl bg-parchment text-2xl" aria-hidden="true">${l.icon}</span>
    <span class="min-w-0 flex-1">
      <span class="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span class="font-semibold">${title}</span>
        ${l.priority === "High" && ready ? `<span class="chip bg-madder/10 text-madder">● ज़रूरी</span>` : ""}
        ${l.needs_review && ready ? `<span class="chip bg-indigo/10 text-indigo">? जाँचें</span>` : ""}
      </span>
      <span class="block truncate text-[15px] text-ink-mute">${sub}</span>
    </span>
    <span class="flex shrink-0 flex-col items-end gap-1 text-right">
      ${STATE_BADGE[l.state] ?? deadlineChip(l)}
      <span class="text-xs text-ink-mute">${esc(l.case_no ?? "")} · ${fmtDate(l.received_at)}</span>
    </span>
  </a>`;
}

export const emptyState = (emoji: string, hi: string, en: string) => `
  <div class="px-4 py-10 text-center">
    <div class="text-4xl" aria-hidden="true">${emoji}</div>
    <div class="mt-2 text-lg font-semibold">${hi}</div>
    <div class="text-ink-mute">${en}</div>
  </div>`;
