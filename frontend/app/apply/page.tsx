"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, closes, day, useApi, when } from "@/lib/api";
import type { App, FieldT } from "@/lib/types";
import { Button, Check, Dialog, Empty, Loading, Note, PageHead, Panel, Score, Status, Tag, type Tone, btnClass, cx, useAction, useToast } from "@/components/ui";

const STATE: Record<string, [string, Tone]> = { idle: ["Not prepared", "grey"], queued: ["Waiting", "blue"], working: ["Filling", "blue"], submitting: ["Sending", "blue"], needs_input: ["Needs answers", "amber"], needs_you: ["Needs you", "amber"], review: ["Ready to approve", "green"], handoff: ["Open in browser", "amber"], submitted: ["Sent", "green"], unconfirmed: ["Check result", "red"], failed: ["Could not prepare", "red"], stopped: ["Stopped", "grey"], stale: ["Form changed", "amber"] };
const BUSY = ["queued", "working", "submitting"];

export default function Apply() {
  const router = useRouter();
  const id = Number(useSearchParams().get("id")) || null;
  const { data, error, reload } = useApi<App[]>("/applications", 4000);
  const open = (data ?? []).filter((a) => !a.applied_at && a.status !== "Rejected");
  const order = ["review", "needs_input", "needs_you", "unconfirmed", "handoff", "stale"];
  const rank = (a: App) => { const i = order.indexOf(a.agent_state); return i < 0 ? 9 : i; };
  return (
    <>
      <PageHead title="Application Automation" text="The agent opens the form, fills it from your confirmed profile and stops. Nothing is sent until you approve it here." />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
        <Panel title="In progress" flush className={cx(id && "hidden lg:block")}>
          {!data ? <Loading error={error} /> : !open.length ? <Empty title="No open applications">Choose Prepare application on an internship you like. <Link className="font-semibold text-blue underline" href="/match/">See your best matches</Link></Empty> :
            [...open].sort((a, b) => rank(a) - rank(b)).map((a) => <button key={a.id} aria-pressed={a.id === id} onClick={() => router.replace(`/apply/?id=${a.id}`, { scroll: false })} className={cx("block w-full border-b border-line px-5 py-3 text-left last:border-0", a.id === id ? "bg-blue-wash" : "hover:bg-sunk")}><span className="block font-semibold">{a.title}</span><span className="mb-1.5 block text-sm text-soft">{a.company}</span><Tag tone={STATE[a.agent_state]?.[1]}>{STATE[a.agent_state]?.[0]}</Tag></button>)}
        </Panel>
        {id ? <Work key={id} id={id} changed={reload} back={() => router.replace("/apply/", { scroll: false })} /> : <Panel className="hidden lg:block"><Empty title="Choose an application">Its answers, documents and screenshots open here.</Empty></Panel>}
      </div>
    </>
  );
}

function Work({ id, changed, back }: { id: number; changed: () => void; back: () => void }) {
  const { data: a, error, reload, setData } = useApi<App>(`/applications/${id}`);
  const [edits, setEdits] = useState<Record<string, string>>({}), [remember, setRemember] = useState<string[]>([]), [anyway, setAnyway] = useState(false);
  const { run, busy } = useAction();
  const toast = useToast();
  const active = !!a && (BUSY.includes(a.agent_state));
  useEffect(() => { if (!active) return; const t = setInterval(reload, 1200); return () => clearInterval(t); }, [active, reload]);
  useEffect(() => { changed(); }, [a?.agent_state]);
  if (!a) return <Loading error={error} />;
  const post = (path: string, body: object = {}) => run(path, async () => setData(await api(`/applications/${id}/${path}`, "POST", body)));
  const patch = (b: object, m?: string) => run("patch", async () => setData(await api(`/applications/${id}`, "PATCH", b)), m);
  const dirty = Object.keys(edits).length;
  const saveAnswers = () => run("answers", async () => { setData(await api(`/applications/${id}/answers`, "PUT", { answers: edits, remember: remember.filter((k) => edits[k]) })); setEdits({}); setRemember([]); }, "Answers saved");
  const sent = !!a.applied_at, hasForm = !!a.apply_url && !a.manual_only;
  const [label, tone] = STATE[a.agent_state] ?? ["", "grey"];
  const fields = a.plan?.steps.flatMap((s) => s.fields) ?? [];
  const copyAll = () => navigator.clipboard.writeText(fields.filter((f) => f.answer.value).map((f) => `${f.label}\n${f.answer.value}`).join("\n\n")).then(() => toast("Answers copied"));
  return (
    <div className="grid min-w-0 gap-6">
      <Panel>
        <Button className="mb-4 lg:hidden" onClick={back}>Back to list</Button>
        <div className="flex flex-wrap items-start justify-between gap-4"><div className="min-w-0 flex-1 basis-60"><h2 className="!text-2xl">{a.title}</h2><p className="text-soft">{a.company}{a.location && `, ${a.location}`}{a.deadline && <span className="text-amber">{` (${closes(a.deadline).toLowerCase()})`}</span>}</p></div><div className="flex items-center gap-3"><Score value={a.score} /><Status value={a.status} /></div></div>

        <div className="mt-5 grid gap-4">
          {sent ? <Note tone="green">Applied on {day(a.applied_at)}. {a.submitted_by === "me" ? "You marked this yourself." : a.submitted_by === "auto" ? "Sent by Trusted Auto Apply." : "You approved it and the site confirmed it."} <Link className="font-semibold underline" href={`/tracker/?id=${a.id}`}>Open in tracker</Link></Note>
            : <Note tone={a.agent_state === "idle" ? "blue" : tone}><strong>{label}.</strong> {a.agent_state === "idle" ? (a.manual_only ? `${a.manual_only} does not allow automated applying. Apply on their site, or add the company’s own form link on the internship’s page.` : a.apply_url ? "Check the resume and letter below, then prepare it." : "There is no application link yet. Add one on the internship’s page.") : a.agent_message}</Note>}
          {!sent && a.similar?.map((s) => <Note key={s.id} tone="amber">You already applied for {s.title} at {s.company} on {day(s.applied_at)}.</Note>)}
          {!sent && a.resume?.warnings.map((w) => <Note key={w} tone="amber">{w}</Note>)}
          {!sent && a.agent_state === "review" && a.blocked && <Note tone="amber">{a.blocked}</Note>}
          {!sent && <div className="flex flex-wrap gap-2">
            {a.agent_state === "review" && !a.blocked && <Button kind="main" disabled={dirty > 0 || (!!a.similar?.length && !anyway)} busy={busy === "approve"} onClick={() => window.confirm(`Send this application to ${a.company}? It cannot be taken back.`) && post("approve", { despite_similar: anyway })}>Approve and send</Button>}
            {active ? <Button kind="danger" onClick={() => run("stop", async () => { await api("/pause", "POST", { paused: true }); await api("/pause", "POST", { paused: false }); setTimeout(reload, 800); }, "Stopping")}>Stop</Button> : hasForm && <Button kind={a.agent_state === "review" && !a.blocked ? "plain" : "main"} busy={busy === "prepare"} disabled={dirty > 0} onClick={() => post("prepare")}>{a.plan ? "Prepare again" : "Prepare application"}</Button>}
            {hasForm && !active && <Button busy={busy === "handoff"} onClick={() => post("handoff")}>Finish in browser</Button>}
            {a.agent_state === "needs_you" && hasForm && <Button onClick={() => run("login", () => api(`/applications/${id}/login`, "POST"), "Opening the agent’s browser. Sign in there, then prepare again.")}>Sign in</Button>}
            {a.apply_url && <a className={btnClass()} href={a.apply_url} target="_blank" rel="noreferrer">Open the form myself</a>}
            {!active && <Button onClick={() => window.confirm("Mark this as applied? Do this only after you have sent it yourself.") && patch({ status: "Applied" }, "Marked as applied")}>I have applied</Button>}
          </div>}
          {!sent && a.agent_state === "review" && !!a.similar?.length && <Check checked={anyway} onChange={setAnyway} label="Send this one as well. It is a different opening." />}
          {a.trusted_reasons && !sent && a.plan && <p className="text-sm text-soft">{a.trusted_reasons.length ? `Trusted Auto Apply will not send this: ${a.trusted_reasons.join("; ").toLowerCase()}.` : "This meets every Trusted Auto Apply rule."}</p>}
        </div>

        <div className="mt-6 grid gap-4 border-t border-line pt-5 sm:grid-cols-2">
          <label><span className="mb-1 block text-sm font-semibold">Resume</span>{a.resumes?.length ? <select disabled={sent || active} value={a.resume?.id ?? ""} onChange={(e) => patch({ resume_id: Number(e.target.value) }, "Resume changed")}>{!a.resume && <option value="">Choose</option>}{a.resume && !a.resumes.some((r) => r.id === a.resume!.id) && <option value={a.resume.id}>{a.resume.label} (removed)</option>}{a.resumes.map((r) => <option key={r.id} value={r.id}>{r.label}{r.id === a.best_resume ? " (best fit)" : ""}</option>)}</select> : <Link className="text-blue underline" href="/resumes/">Upload a resume</Link>}</label>
          <div><span className="mb-1 block text-sm font-semibold">Cover letter</span><div className="flex flex-wrap items-center gap-2"><Link className={btnClass()} href={`/letters/?job=${a.job_id}`}>{a.letter ? "Read or edit" : "Write one"}</Link>{a.letter && <a className={btnClass()} href={`/api/letters/${a.letter.id}/pdf`}>PDF</a>}{!!a.letter?.warnings.length && <Tag tone="amber">{a.letter.warnings.length} to check</Tag>}</div></div>
        </div>
      </Panel>

      {a.plan?.steps.map((s, n) => (
        <Panel key={n} flush title={a.plan!.steps.length > 1 ? `Form page ${n + 1}` : "Answers"} action={<div className="flex gap-2">{n === 0 && <Button onClick={copyAll}>Copy answers</Button>}{s.screen && <Shot id={id} n={String(n + 1)} stamp={a.plan!.prepared_at} />}</div>}>
          {s.problem && <Note tone="red" className="m-4">{s.problem}</Note>}
          {s.fields.map((f) => <Answer key={f.key} f={f} locked={sent || active} value={edits[f.key]} set={(v) => setEdits((e) => { const c = { ...e }; if (v === f.answer.value) delete c[f.key]; else c[f.key] = v; return c; })} keep={remember.includes(f.key)} setKeep={(v) => setRemember(v ? [...remember, f.key] : remember.filter((k) => k !== f.key))} />)}
        </Panel>))}
      {a.plan?.more && <p className="text-soft">This form has more pages. They open once the questions above are answered.</p>}
      {dirty > 0 && <div className="sticky bottom-4 z-10 flex items-center justify-between gap-3 rounded-xl border border-blue bg-panel px-5 py-3 shadow-lg"><span className="font-medium">{dirty} answer{dirty > 1 && "s"} changed</span><span className="flex gap-2"><Button onClick={() => setEdits({})}>Discard</Button><Button kind="main" busy={busy === "answers"} onClick={saveAnswers}>Save answers</Button></span></div>}

      <Panel title="Activity" action={(a.agent_state === "submitted" && a.submitted_by !== "me") || a.agent_state === "unconfirmed" ? <Shot id={id} n="sent" stamp={a.updated_at} label="Screenshot after sending" /> : undefined}>
        <ol className="space-y-2">{[...(a.events ?? [])].reverse().map((e, i) => <li key={i} className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-3 text-sm"><time className="text-soft">{when(e.at)}</time><span>{e.message}</span></li>)}</ol>
        {!sent && !active && <Button kind="danger" className="mt-5" onClick={() => window.confirm("Remove this application and its history? The internship stays in your list.") && run("rm", async () => { await api(`/applications/${id}`, "DELETE"); changed(); back(); }, "Removed")}>Remove application</Button>}
      </Panel>
    </div>
  );
}

const ANS: Record<string, [string, Tone]> = { ready: ["Ready", "green"], review: ["Check this", "amber"], needs_input: ["Your answer needed", "red"], blank: ["Left empty", "grey"], manual: ["Only you", "amber"] };
function Answer({ f, value, set, locked, keep, setKeep }: { f: FieldT; value?: string; set: (v: string) => void; locked: boolean; keep: boolean; setKeep: (v: boolean) => void }) {
  const v = value ?? f.answer.value, [label, tone] = ANS[f.answer.state];
  const fixed = locked || f.answer.state === "manual" || f.type === "file";
  const many = v ? v.split("\n") : [];
  return (
    <div className={cx("grid gap-x-5 gap-y-2 border-b border-line px-5 py-4 last:border-0 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)]", f.answer.state === "needs_input" && value === undefined && "bg-red-wash/40")}>
      <div><p className="font-medium break-words">{f.label || "Unnamed box"}{f.required && <span className="text-red" title="Required"> *</span>}</p><div className="mt-1"><Tag tone={value !== undefined ? "blue" : tone}>{value !== undefined ? "Changed" : label}</Tag></div></div>
      <div className="min-w-0">
        {f.type === "file" ? <p>{{ resume: "Your resume file", letter: "Your cover letter as PDF" }[f.answer.value] ?? "No file"}</p> : f.answer.state === "manual" ? <p className="text-soft">Complete this in the browser</p>
          : f.type === "checkboxes" ? <div className="flex flex-wrap gap-x-5 gap-y-2">{f.options.map((o) => <label key={o} className="flex items-center gap-2"><input type="checkbox" disabled={fixed} checked={many.includes(o)} onChange={(e) => set(f.options.filter((x) => (x === o ? e.target.checked : many.includes(x))).join("\n"))} />{o}</label>)}</div>
          : f.type === "checkbox" ? <label className="flex items-center gap-2"><input type="checkbox" disabled={fixed} checked={v === "yes"} onChange={(e) => set(e.target.checked ? "yes" : "")} />Yes, tick this box</label>
          : f.options.length ? <select aria-label={f.label} disabled={fixed} value={v} onChange={(e) => set(e.target.value)}><option value="">Choose an answer</option>{f.options.map((o) => <option key={o}>{o}</option>)}</select>
          : f.type === "textarea" ? <textarea aria-label={f.label} rows={Math.min(10, Math.max(3, Math.ceil(v.length / 75)))} disabled={fixed} value={v} onChange={(e) => set(e.target.value)} /> : <input aria-label={f.label} type={f.type === "date" ? "date" : "text"} disabled={fixed} value={v} onChange={(e) => set(e.target.value)} />}
        {value !== undefined && value && f.type !== "checkbox" ? <div className="mt-2 text-sm"><Check checked={keep} onChange={setKeep} label="Use this answer on later forms too" /></div> : (f.answer.source || f.answer.reason) && <p className="mt-1.5 text-sm text-soft">{[f.answer.source && `From: ${f.answer.source}.`, f.answer.reason].filter(Boolean).join(" ")}</p>}
      </div>
    </div>
  );
}

function Shot({ id, n, stamp, label = "Screenshot" }: { id: number; n: string; stamp: string; label?: string }) {
  const [open, setOpen] = useState(false);
  return <><Button onClick={() => setOpen(true)}>{label}</Button><Dialog open={open} onClose={() => setOpen(false)} title="The form as the agent left it" wide><img alt="Screenshot of the filled form" className="w-full rounded border border-line" src={`/api/applications/${id}/screen/${n}?t=${encodeURIComponent(stamp)}`} /></Dialog></>;
}
