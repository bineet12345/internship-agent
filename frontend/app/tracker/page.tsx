"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { STATUSES, api, day, localInput, useApi, when } from "@/lib/api";
import type { App } from "@/lib/types";
import { Button, Dialog, Empty, Field, Loading, PageHead, Panel, Score, Status, btnClass, cx, useAction } from "@/components/ui";

export default function Tracker() {
  const router = useRouter(), params = useSearchParams();
  const id = Number(params.get("id")) || null, status = params.get("status") ?? "";
  const { data, error, reload } = useApi<App[]>("/applications", 10000);
  const [q, setQ] = useState("");
  const { run } = useAction();
  const all = data ?? [];
  const rows = all.filter((a) => (!status || a.status === status) && (!q || `${a.title} ${a.company} ${a.notes}`.toLowerCase().includes(q.toLowerCase())));
  const go = (o: { id?: number; status?: string }) => { const p = new URLSearchParams(); if (o.status) p.set("status", o.status); if (o.id) p.set("id", String(o.id)); router.replace(`/tracker/${p.size ? "?" + p : ""}`, { scroll: false }); };
  return (
    <>
      <PageHead title="Application Tracker" text="Each internship can have only one application, so you cannot apply twice by accident."><a className={btnClass()} href="/api/applications/export.csv">Export CSV</a></PageHead>
      <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">{["", ...STATUSES].map((s) => { const n = s ? all.filter((a) => a.status === s).length : all.length; return <button key={s} aria-pressed={status === s} onClick={() => go({ status: s })} className={cx("rounded-md border px-3 py-1.5 text-sm font-medium", status === s ? "border-blue bg-blue-wash" : "border-line bg-panel hover:bg-sunk", !n && status !== s && "text-soft")}>{s || "All"} <span className="text-soft">{n}</span></button>; })}</div>
      <input type="search" className="mb-4 sm:!w-80" aria-label="Search applications" placeholder="Search company, title or notes" value={q} onChange={(e) => setQ(e.target.value)} />
      <Panel flush className="overflow-x-auto">
        {!data ? <Loading error={error} /> : !rows.length ? <Empty title={all.length ? "No applications here" : "Nothing tracked yet"}>{all.length ? "Choose another status or clear the search." : "Shortlist an internship and it appears here."}</Empty> :
          <table className="w-full min-w-[820px]"><thead className="text-sm"><tr className="border-b border-line"><th className="py-2.5 pl-5">Internship</th><th>Status</th><th>Match</th><th>Applied</th><th>Resume</th><th>Letter</th><th className="pr-5">Follow up</th></tr></thead>
            <tbody>{rows.map((a) => { const late = a.follow_up && new Date(a.follow_up + "T23:59") < new Date(); return <tr key={a.id} className="border-b border-line last:border-0 hover:bg-sunk">
              <td className="py-3 pr-4 pl-5"><button className="text-left" onClick={() => go({ id: a.id, status })}><span className="block font-semibold">{a.title}</span><span className="text-sm text-soft">{a.company}</span></button></td>
              <td className="pr-4"><select aria-label={`Status of ${a.title}`} className="!w-auto" value={a.status} onChange={(e) => run("s", async () => { await api(`/applications/${a.id}`, "PATCH", { status: e.target.value }); reload(); }, `Moved to ${e.target.value}`)}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></td>
              <td className="pr-4"><Score value={a.score} /></td><td className="pr-4 whitespace-nowrap">{day(a.applied_at) || <span className="text-soft">Not yet</span>}</td><td className="pr-4">{a.resume?.label ?? <span className="text-soft">None</span>}</td><td className="pr-4">{a.letter ? <a className="text-blue underline" href={`/api/letters/${a.letter.id}/pdf`}>PDF</a> : <span className="text-soft">None</span>}</td><td className={cx("pr-5 whitespace-nowrap", late && "font-semibold text-amber")}>{day(a.follow_up) || <span className="text-soft">None</span>}</td></tr>; })}</tbody></table>}
      </Panel>
      {id && <Detail id={id} close={() => go({ status })} changed={reload} />}
    </>
  );
}

function Detail({ id, close, changed }: { id: number; close: () => void; changed: () => void }) {
  const { data: a, error, setData } = useApi<App>(`/applications/${id}`);
  const [v, setV] = useState({ notes: "", follow_up: "", interview_at: "", applied_at: "" });
  const { run, busy } = useAction();
  useEffect(() => { if (a) setV({ notes: a.notes, follow_up: a.follow_up ?? "", interview_at: localInput(a.interview_at), applied_at: a.applied_at ? localInput(a.applied_at).slice(0, 10) : "" }); }, [a?.id, a?.updated_at]);
  return (
    <Dialog open onClose={close} title={a ? `${a.title}, ${a.company}` : "Application"} wide>
      {!a ? <Loading error={error} /> : <div className="grid gap-6">
        <div className="flex flex-wrap items-center gap-3"><Status value={a.status} /><Score value={a.score} /><span className="text-soft">{a.resume ? `Resume: ${a.resume.label}` : "No resume"}</span><span className="ml-auto flex gap-2">{a.apply_url && <a className={btnClass()} target="_blank" rel="noreferrer" href={a.apply_url}>Open link</a>}<Link className={btnClass()} href={`/apply/?id=${a.id}`}>Open application</Link></span></div>
        <form className="grid gap-4 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run("s", async () => { setData(await api(`/applications/${id}`, "PATCH", { notes: v.notes, follow_up: v.follow_up || null, interview_at: v.interview_at ? new Date(v.interview_at).toISOString() : null, ...(a.applied_at && v.applied_at !== localInput(a.applied_at).slice(0, 10) && v.applied_at ? { applied_at: v.applied_at } : {}) })); changed(); }, "Saved"); }}>
          <Field label="Applied on"><input type="date" disabled={!a.applied_at} value={v.applied_at} onChange={(e) => setV({ ...v, applied_at: e.target.value })} /></Field><Field label="Follow up on"><input type="date" value={v.follow_up} onChange={(e) => setV({ ...v, follow_up: e.target.value })} /></Field><Field label="Interview" hint="You get a reminder the day before"><input type="datetime-local" value={v.interview_at} onChange={(e) => setV({ ...v, interview_at: e.target.value })} /></Field>
          <Field label="Notes" className="sm:col-span-3"><textarea rows={4} value={v.notes} placeholder="Recruiter name, round details, questions asked" onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
          <div><Button kind="main" type="submit" busy={busy === "s"}>Save</Button></div>
        </form>
        <div><h3 className="mb-2">History</h3><ol className="space-y-2">{[...(a.events ?? [])].reverse().map((e, i) => <li key={i} className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-3 text-sm"><time className="text-soft">{when(e.at)}</time><span>{e.message}</span></li>)}</ol></div>
      </div>}
    </Dialog>
  );
}
