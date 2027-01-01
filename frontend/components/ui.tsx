"use client";
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import type { Req } from "@/lib/types";

const cx = (...c: (string | number | false | null | undefined)[]) => c.filter(Boolean).join(" ");

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "main" | "plain" | "quiet" | "danger"; busy?: boolean };
const btn = { main: "bg-blue text-blue-ink hover:brightness-110", plain: "border border-line bg-panel hover:bg-sunk", quiet: "text-blue hover:bg-blue-wash", danger: "border border-line text-red hover:bg-red-wash" };
export const btnClass = (kind: keyof typeof btn = "plain", extra = "") => cx("inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-sm font-semibold whitespace-nowrap", btn[kind], extra);
export function Button({ kind = "plain", busy, className, children, disabled, ...p }: BtnProps) {
  return <button type="button" {...p} disabled={disabled || busy} aria-busy={busy} className={btnClass(kind, className)}>{busy ? "Working…" : children}</button>;
}

export function Panel({ title, action, children, className, flush }: { title?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={cx("min-w-0 rounded-xl border border-line bg-panel", className)}>
      {(title || action) && <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">{title && <h2>{title}</h2>}{action}</header>}
      <div className={flush ? "" : "p-5"}>{children}</div>
    </section>
  );
}

export function PageHead({ title, children, text }: { title: string; text?: React.ReactNode; children?: React.ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><h1>{title}</h1>{text && <p className="mt-1.5 max-w-[68ch] text-soft">{text}</p>}</div><div className="flex flex-wrap gap-2">{children}</div></div>;
}

export function Field({ label, hint, children, className }: { label: React.ReactNode; hint?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return <label className={cx("block", className)}><span className="mb-1 block text-sm font-semibold">{label}</span>{children}{hint && <span className="mt-1 block text-sm text-soft">{hint}</span>}</label>;
}

export function Check({ label, hint, checked, onChange, disabled }: { label: React.ReactNode; hint?: React.ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return <label className={cx("flex items-start gap-3", disabled && "opacity-60")}><input type="checkbox" className="mt-0.5" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /><span><span className="font-medium">{label}</span>{hint && <span className="block text-sm text-soft">{hint}</span>}</span></label>;
}

const tones = { blue: "bg-blue-wash text-blue", green: "bg-green-wash text-green", amber: "bg-amber-wash text-amber", red: "bg-red-wash text-red", grey: "bg-sunk text-soft" };
export type Tone = keyof typeof tones;
export function Tag({ tone = "grey", children }: { tone?: Tone; children: React.ReactNode }) {
  return <span className={cx("inline-flex items-center rounded px-2 py-0.5 text-[13px] font-semibold whitespace-nowrap", tones[tone])}>{children}</span>;
}
const statusTone: Record<string, Tone> = { Discovered: "grey", Shortlisted: "blue", "Ready to Apply": "blue", "Awaiting Approval": "amber", Applied: "green", Assessment: "amber", Interview: "amber", Selected: "green", Rejected: "red" };
export const Status = ({ value }: { value: string }) => <Tag tone={statusTone[value]}>{value}</Tag>;
const recTone: Record<string, Tone> = { Apply: "green", "Worth a try": "blue", "Skip for now": "grey", "Not eligible": "red", "Needs a look": "amber" };
export const Recommendation = ({ value }: { value: string }) => <Tag tone={recTone[value]}>{value}</Tag>;

/** One segment per required skill: filled = you have it, half = a related skill, hollow = missing. */
export function MatchStrip({ rows, wide }: { rows: Req[]; wide?: boolean }) {
  if (!rows.length) return <span className="text-sm text-soft">No skills listed</span>;
  const order = { have: 0, related: 1, missing: 2 };
  const sorted = [...rows].sort((a, b) => order[a.state] - order[b.state]);
  const have = rows.filter((r) => r.state === "have").length;
  return (
    <span role="img" aria-label={`${have} of ${rows.length} required skills`} title={sorted.map((r) => `${r.skill}: ${r.state === "have" ? "yes" : r.state === "related" ? `related (${r.proof[0]})` : "missing"}`).join("\n")} className={cx("flex gap-[3px]", wide ? "h-3.5 w-full" : "h-3 w-28")}>
      {sorted.map((r) => <span key={r.skill} className={cx("min-w-[3px] flex-1 rounded-[3px] border", r.state === "missing" ? "border-soft/50" : "border-blue", r.state === "have" && "bg-blue")} style={r.state === "related" ? { background: "linear-gradient(to top, var(--blue) 50%, transparent 50%)" } : undefined} />)}
    </span>
  );
}
export const Score = ({ value, big }: { value: number; big?: boolean }) => <span className={cx("font-bold tracking-tight", big ? "text-5xl" : "text-lg")}>{value}<span className={big ? "text-2xl" : "text-sm"}>%</span></span>;

export function Note({ tone = "blue", children, className }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  return <div className={cx("rounded-lg px-4 py-3 text-sm", tones[tone], className)}><div className="text-ink">{children}</div></div>;
}
export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return <div className="px-5 py-12 text-center"><p className="text-lg font-semibold">{title}</p><div className="mx-auto mt-1.5 max-w-[52ch] text-soft">{children}</div></div>;
}
export const Loading = ({ error }: { error?: string }) => error ? <Note tone="red">{error}</Note> : <p className="py-10 text-center text-soft" role="status">Loading…</p>;

export function Dialog({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => { const d = ref.current; if (!d) return; if (open && !d.open) d.showModal(); if (!open && d.open) d.close(); }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby={id} className={cx("max-h-[90dvh] w-[calc(100vw-2rem)] overflow-auto p-0", wide ? "max-w-3xl" : "max-w-xl")}>
      {open && <><header className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-panel px-5 py-3"><h2 id={id}>{title}</h2><Button kind="quiet" onClick={onClose}>Close</Button></header><div className="p-5">{children}</div></>}
    </dialog>
  );
}

/** Type and press Enter or comma to add; Backspace on an empty box removes the last one. */
export function TagInput({ value, onChange, suggestions = [], label }: { value: string[]; onChange: (v: string[]) => void; suggestions?: string[]; label: string }) {
  const [text, setText] = useState("");
  const id = useId();
  const add = (raw: string) => { const items = raw.split(",").map((x) => x.trim()).filter((x) => x && !value.some((v) => v.toLowerCase() === x.toLowerCase())); if (items.length) onChange([...value, ...items]); setText(""); };
  return (
    <div className="flex flex-wrap items-center gap-1.5 rounded-md border border-line bg-panel p-1.5 focus-within:border-blue">
      {value.map((v) => <span key={v} className="inline-flex max-w-full items-center gap-1 rounded bg-blue-wash px-2 py-0.5 text-sm font-medium"><span className="break-words min-w-0">{v}</span><button type="button" aria-label={`Remove ${v}`} className="px-0.5 text-soft hover:text-red" onClick={() => onChange(value.filter((x) => x !== v))}>×</button></span>)}
      <input aria-label={label} list={id} value={text} placeholder="Type and press Enter" className="!w-auto min-w-36 flex-1 !border-0 !bg-transparent !p-1 !outline-none" onChange={(e) => (e.target.value.endsWith(",") ? add(e.target.value) : setText(e.target.value))}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(text); } else if (e.key === "Backspace" && !text && value.length) onChange(value.slice(0, -1)); }} onBlur={() => text && add(text)} />
      <datalist id={id}>{suggestions.map((s) => <option key={s} value={s} />)}</datalist>
    </div>
  );
}

// ---- short messages after an action ----
const ToastCtx = createContext<(m: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastHost({ children }: { children: React.ReactNode }) {
  const [t, set] = useState<{ m: string; bad?: boolean; n: number } | null>(null);
  const show = useCallback((m: string, bad?: boolean) => set({ m, bad, n: Date.now() }), []);
  useEffect(() => { if (!t) return; const x = setTimeout(() => set(null), t.bad ? 9000 : 4000); return () => clearTimeout(x); }, [t]);
  return <ToastCtx.Provider value={show}>{children}<div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-5 z-50 flex justify-center px-4">{t && <div className={cx("pointer-events-auto flex max-w-xl items-start gap-3 rounded-lg px-4 py-3 text-sm font-medium shadow-lg", t.bad ? "bg-red text-panel" : "bg-ink text-page")}><span>{t.m}</span><button className="opacity-80" onClick={() => set(null)}>Dismiss</button></div>}</div></ToastCtx.Provider>;
}
/** Runs an action, shows its error, and reports whether it is still running. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const run = useCallback(async (name: string, fn: () => Promise<unknown>, done?: string) => {
    setBusy(name);
    try { await fn(); if (done) toast(done); return true; } catch (e) { toast((e as Error).message, true); return false; } finally { setBusy(""); }
  }, [toast]);
  return { busy, run };
}
export { cx };
