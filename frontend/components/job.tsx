"use client";
import Link from "next/link";
import { useState } from "react";
import { api, closes, day } from "@/lib/api";
import type { Job, Req } from "@/lib/types";
import { Button, Field, MatchStrip, Note, Recommendation, Score, Status, Tag, btnClass, cx, useAction } from "./ui";

export function JobRow({ job, on, pick }: { job: Job; on: boolean; pick: () => void }) {
  const c = closes(job.deadline);
  return (
    <button onClick={pick} aria-pressed={on} className={cx("grid w-full grid-cols-[3.25rem_minmax(0,1fr)] gap-x-3 border-b border-line px-4 py-3 text-left", on ? "bg-blue-wash" : "hover:bg-sunk")}>
      <Score value={job.score} />
      <span className="min-w-0">
        <span className="block font-semibold break-words">{job.title}</span>
        <span className="block text-sm text-soft">{job.company}{job.location && `, ${job.location}`}</span>
        <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5"><MatchStrip rows={job.required} />{job.application ? <Status value={job.application.status} /> : <Recommendation value={job.recommendation} />}{job.stipend && <span className="text-sm">{job.stipend}</span>}{c && <span className="text-sm text-amber">{c}</span>}</span>
      </span>
    </button>
  );
}

/** Buttons that move an internship forward. Shared by Find and Matching. */
export function JobActions({ job, changed }: { job: Job; changed: () => void }) {
  const { run, busy } = useAction();
  const start = () => api<{ application_id: number }>(`/jobs/${job.id}/start`, "POST");
  return (
    <div className="flex flex-wrap gap-2">
      {job.application ? <Link className={btnClass("main")} href={`/apply/?id=${job.application.id}`}>Open application</Link>
        : <Button kind="main" busy={busy === "start"} onClick={() => run("start", async () => { const { application_id } = await start(); if (!job.manual_only && job.apply_url) await api(`/applications/${application_id}/prepare`, "POST"); location.assign(`/apply/?id=${application_id}`); })}>{job.manual_only || !job.apply_url ? "Start application" : "Prepare application"}</Button>}
      {!job.application && <Button busy={busy === "save"} onClick={() => run("save", async () => { await start(); changed(); }, "Saved to your tracker as Shortlisted")}>Shortlist</Button>}
      {job.url && <a className={btnClass()} href={job.url} target="_blank" rel="noreferrer">Open listing</a>}
      <Link className={btnClass()} href={`/letters/?job=${job.id}`}>Cover letter</Link>
      {!job.application && <Button kind="quiet" onClick={() => run("hide", async () => { await api(`/jobs/${job.id}`, "PATCH", { dismissed: !job.dismissed }); changed(); }, job.dismissed ? "Shown again" : "Hidden")}>{job.dismissed ? "Show again" : "Hide"}</Button>}
    </div>
  );
}

export function Facts({ job }: { job: Job }) {
  const rows: [string, React.ReactNode][] = [["Location", [job.location, job.work_mode && !job.location.includes(job.work_mode) ? job.work_mode : ""].filter(Boolean).join(", ")], ["Stipend", job.stipend || (job.paid === false ? "Unpaid" : job.paid ? "Paid, amount not stated" : "")], ["Duration", job.duration], ["Deadline", job.deadline && `${day(job.deadline)} (${closes(job.deadline).toLowerCase()})`], ["Posted", day(job.posted_at)],
    ["Source", job.source === "Himalayas" ? <a className="text-blue underline" href="https://himalayas.app" target="_blank" rel="noreferrer">Himalayas</a> : job.source]];
  return <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">{rows.map(([k, v]) => <div key={k}><dt className="text-sm text-soft">{k}</dt><dd className={v ? "font-medium" : "text-soft"}>{v || "Not stated"}</dd></div>)}</dl>;
}

export function Warnings({ job }: { job: Job }) {
  return <>
    {job.blockers.map((b) => <Note key={b} tone="red">{b}</Note>)}
    {job.similar?.map((s) => <Note key={s.id} tone="amber">You applied for {s.title} at {s.company} on {day(s.applied_at)}. Check that this is a different opening.</Note>)}
    {job.manual_only && <Note tone="amber">{job.manual_only} does not allow apps to apply for you. Open the listing; if it leads to a company form, paste that form’s link below and the agent can fill it.</Note>}
  </>;
}

export function ApplyLink({ job, changed }: { job: Job; changed: () => void }) {
  const [url, setUrl] = useState(job.apply_url), [deadline, setDeadline] = useState(job.deadline ?? "");
  const { run, busy } = useAction();
  return (
    <form className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_11rem_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); run("s", async () => { await api(`/jobs/${job.id}`, "PATCH", { apply_url: url, deadline: deadline || null }); changed(); }, "Saved"); }}>
      <Field label="Application form link"><input type="url" value={url} placeholder="https://" onChange={(e) => setUrl(e.target.value)} /></Field>
      <Field label="Deadline"><input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} /></Field>
      <Button type="submit" busy={busy === "s"}>Save</Button>
    </form>
  );
}

export function Requirements({ rows, title, know }: { rows: Req[]; title: string; know?: (skill: string) => void }) {
  if (!rows.length) return null;
  const mark = { have: ["green", "You have it"], related: ["blue", "Related"], missing: ["grey", "Missing"] } as const;
  return (
    <div><h3 className="mb-1">{title}</h3>
      <ul>{rows.map((r) => (
        <li key={r.skill} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line py-2 last:border-0">
          <span className="w-44 font-medium">{r.skill}</span><Tag tone={mark[r.state][0]}>{mark[r.state][1]}</Tag>
          <span className="min-w-0 flex-1 text-sm text-soft">{r.state === "have" ? (r.proof.length ? `Shown in ${r.proof.join(", ")}` : "Listed, but no project shows it") : r.state === "related" ? `You know ${r.proof[0]}, so half credit` : ""}</span>
          {r.state !== "have" && know && <Button kind="quiet" className="!px-2 !py-1" onClick={() => know(r.skill)}>I know this</Button>}
        </li>))}</ul></div>
  );
}
