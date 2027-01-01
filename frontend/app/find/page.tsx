"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, useApi, when } from "@/lib/api";
import type { Job } from "@/lib/types";
import { ApplyLink, Facts, JobActions, JobRow, Warnings } from "@/components/job";
import { Button, Dialog, Empty, Field, Loading, MatchStrip, Note, PageHead, Panel, Recommendation, Score, btnClass, cx, useAction, useToast } from "@/components/ui";

const BLANK = { q: "", mode: "", location: "", paid: "", max_months: "", skill: "", company: "", closes_within: "", min_score: "", sort: "score", show: "open" };

export default function Find() {
  const params = useSearchParams(), router = useRouter();
  const id = Number(params.get("id")) || null;
  const [f, setF] = useState(BLANK), [query, setQuery] = useState("sort=score&show=open"), [more, setMore] = useState(false), [add, setAdd] = useState(false), [report, setReport] = useState(false);
  useEffect(() => { const t = setTimeout(() => setQuery(new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString()), 250); return () => clearTimeout(t); }, [f]);
  const list = useApi<{ total: number; jobs: Job[] }>(`/jobs?${query}`);
  const [shown, setShown] = useState<{ total: number; jobs: Job[] } | null>(null);
  useEffect(() => { if (list.data) setShown(list.data); }, [list.data]);
  const st = useApi<any>("/search/state", 3000);
  const { run, busy } = useAction();
  const toast = useToast();
  const was = useRef(false);
  useEffect(() => { if (was.current && st.data && !st.data.running) { list.reload(); const l = st.data.last; toast(`Search finished. ${l?.new ?? 0} new internship${l?.new === 1 ? "" : "s"}.`); } if (st.data) was.current = st.data.running; }, [st.data?.running]);
  useEffect(() => { if (window.location.hash.startsWith("#add=")) setAdd(true); }, []);
  const pick = (n: number | null) => router.replace(n ? `/find/?id=${n}` : "/find/", { scroll: false });
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const active = Object.entries(f).filter(([k, v]) => v && v !== (BLANK as any)[k] && k !== "q").length;
  const failed = st.data?.last?.sources.filter((s: any) => !s.ok).length ?? 0;
  return (
    <>
      <PageHead title="Find Internships" text={st.data?.last && <>Last search {when(st.data.last.finished)}: {st.data.last.new} new from {st.data.last.sources.length} sources{failed > 0 && `, ${failed} could not be read`}. <button className="font-semibold text-blue underline" onClick={() => setReport(true)}>See details</button></>}>
        <Button onClick={() => setAdd(true)}>Add one yourself</Button><Button kind="main" disabled={st.data?.running} busy={busy === "s"} onClick={() => run("s", async () => { await api("/search/run", "POST"); st.reload(); })}>{st.data?.running ? "Searching…" : "Search now"}</Button>
      </PageHead>
      {st.data && !st.data.has_profile && <Note tone="amber" className="mb-4">Upload your resume first. Without it every internship gets a low score.</Note>}
      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-[minmax(0,1fr)_10rem_auto]">
        <input className="col-span-2 sm:col-span-1" type="search" aria-label="Search internships" placeholder="Search title, company or description" value={f.q} onChange={set("q")} />
        <select aria-label="Sort" value={f.sort} onChange={set("sort")}><option value="score">Best match</option><option value="newest">Newest</option><option value="deadline">Closing first</option></select>
        <Button aria-expanded={more} onClick={() => setMore(!more)}>Filters{active > 0 && ` (${active})`}</Button>
      </div>
      {more && <Panel className="mb-4"><div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
        <Field label="Work mode"><select value={f.mode} onChange={set("mode")}><option value="">Any</option><option>Remote</option><option>Hybrid</option><option>On-site</option></select></Field>
        <Field label="Location"><input value={f.location} onChange={set("location")} placeholder="Bengaluru" /></Field><Field label="Company"><input value={f.company} onChange={set("company")} /></Field>
        <Field label="Required skill"><input value={f.skill} onChange={set("skill")} placeholder="Python" /></Field>
        <Field label="Pay"><select value={f.paid} onChange={set("paid")}><option value="">Any</option><option value="yes">Paid</option><option value="no">Unpaid</option></select></Field>
        <Field label="Duration"><select value={f.max_months} onChange={set("max_months")}><option value="">Any</option><option value="3">Up to 3 months</option><option value="6">Up to 6 months</option></select></Field>
        <Field label="Deadline"><select value={f.closes_within} onChange={set("closes_within")}><option value="">Any</option><option value="7">Within 7 days</option><option value="30">Within 30 days</option></select></Field>
        <Field label="Match"><select value={f.min_score} onChange={set("min_score")}><option value="">Any</option><option value="50">50% or more</option><option value="70">70% or more</option></select></Field>
        <Field label="Show"><select value={f.show} onChange={set("show")}><option value="open">Open</option><option value="all">Open and closed</option><option value="hidden">Hidden</option></select></Field>
        <div className="flex items-end"><Button onClick={() => setF(BLANK)}>Clear</Button></div></div></Panel>}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <Panel flush className={cx("overflow-hidden lg:max-h-[calc(100dvh-7rem)] lg:overflow-y-auto", id && "hidden lg:block")}>
          {!shown ? <Loading error={list.error} /> : shown.jobs.length ? <><p className="border-b border-line px-4 py-2 text-sm text-soft">{shown.total} internship{shown.total !== 1 && "s"}</p>{shown.jobs.map((j) => <JobRow key={j.id} job={j} on={j.id === id} pick={() => pick(j.id)} />)}</> : <Empty title={st.data?.last ? "Nothing matches" : "No internships yet"}>{st.data?.last ? "Change the filters, or widen your roles and locations in Settings." : "Press Search now. The first search takes a minute or two."}</Empty>}
        </Panel>
        {id ? <Detail id={id} back={() => pick(null)} changed={list.reload} /> : <Panel title="Also search these sites yourself" className="hidden lg:block"><Elsewhere links={st.data?.links ?? []} /></Panel>}
      </div>
      {!id && <Panel title="Also search these sites yourself" className="mt-6 lg:hidden"><Elsewhere links={st.data?.links ?? []} /></Panel>}
      <AddJob open={add} close={() => { setAdd(false); if (window.location.hash) history.replaceState(null, "", "/find/"); }} done={(j) => { setAdd(false); list.reload(); pick(j.id); }} />
      <Dialog open={report} onClose={() => setReport(false)} title="Last search" wide><table className="w-full text-sm"><thead><tr><th className="py-2">Source</th><th>Suitable</th><th>Result</th></tr></thead><tbody>{[...(st.data?.last?.sources ?? [])].sort((a: any, b: any) => Number(a.ok) - Number(b.ok) || b.found - a.found).map((s: any) => <tr key={s.name} className="border-t border-line"><td className="py-2 pr-3 font-medium">{s.name}</td><td className="pr-3">{s.found}</td><td className={s.ok ? "text-soft" : "text-red"}>{s.ok ? "Read" : s.message}</td></tr>)}</tbody></table></Dialog>
    </>
  );
}

function Elsewhere({ links }: { links: { name: string; url: string }[] }) {
  const [origin, setOrigin] = useState("");
  const a = useRef<HTMLAnchorElement>(null);
  useEffect(() => setOrigin(window.location.origin), []);
  // React blocks javascript: links, so the bookmark address is set directly.
  useEffect(() => { if (origin && a.current) a.current.setAttribute("href", `javascript:(()=>{const s=String(getSelection()).slice(0,15000);open('${origin}/find/#add='+encodeURIComponent(JSON.stringify({title:document.title.slice(0,200),url:location.href,description:s})))})()`); }, [origin]);
  return (
    <div className="space-y-5">
      <p className="max-w-[62ch] text-soft">These sites do not let apps search or apply for you. The links open with your role filled in. When you find a good one, bring it here to get its score, a cover letter and tracking.</p>
      <div className="flex flex-wrap gap-2">{links.map((l) => <a key={l.name} className={btnClass()} href={l.url} target="_blank" rel="noreferrer">{l.name}</a>)}</div>
      <div><h3>Save with one click</h3><p className="mt-1 max-w-[62ch] text-soft">Drag this button to your bookmarks bar. On any listing, select the description text and press the bookmark.</p><a ref={a} className={btnClass("main", "mt-3 cursor-grab")} onClick={(e) => e.preventDefault()}>Save internship</a></div>
    </div>
  );
}

function Detail({ id, back, changed }: { id: number; back: () => void; changed: () => void }) {
  const { data: j, error, reload } = useApi<Job>(`/jobs/${id}`);
  const all = () => { reload(); changed(); };
  if (!j) return <Loading error={error} />;
  return (
    <Panel>
      <Button className="mb-4 lg:hidden" onClick={back}>Back to list</Button>
      <div className="space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4"><div className="min-w-0 flex-1 basis-64"><h2 className="!text-2xl">{j.title}</h2><p className="text-lg text-soft">{j.company}</p></div><div className="w-52"><div className="flex items-end justify-between"><Score value={j.score} big /><Recommendation value={j.recommendation} /></div><div className="mt-2"><MatchStrip rows={j.required} wide /></div><a className="mt-1.5 block text-sm font-semibold text-blue" href={`/match/?id=${j.id}`}>Why this score</a></div></div>
        <Warnings job={j} /><JobActions job={j} changed={all} /><Facts job={j} /><ApplyLink key={j.id} job={j} changed={all} />
        <div className="border-t border-line pt-4"><h3 className="mb-2">Description</h3><div className="max-w-[75ch] text-[15px] leading-relaxed break-words whitespace-pre-line">{j.description || "No description saved."}</div></div>
      </div>
    </Panel>
  );
}

function AddJob({ open, close, done }: { open: boolean; close: () => void; done: (j: Job) => void }) {
  const E = { title: "", company: "", location: "", url: "", apply_url: "", description: "", deadline: "" };
  const [v, setV] = useState(E);
  const { run, busy } = useAction();
  const toast = useToast();
  useEffect(() => { if (!open) return; const h = window.location.hash; if (h.startsWith("#add=")) try { const d = JSON.parse(decodeURIComponent(h.slice(5))); setV({ ...E, title: String(d.title ?? ""), url: String(d.url ?? ""), description: String(d.description ?? "") }); } catch {} }, [open]);
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  return (
    <Dialog open={open} onClose={close} title="Add an internship" wide>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run("add", async () => { const r = await api("/jobs", "POST", { ...v, apply_url: v.apply_url || v.url, deadline: v.deadline || null }); if (r.duplicate) toast("You already have this internship, so nothing was added."); setV(E); done(r.job); }); }}>
        <div className="flex items-end gap-2 sm:col-span-2"><Field label="Link to the listing" className="flex-1"><input type="url" value={v.url} placeholder="https://" onChange={set("url")} /></Field><Button busy={busy === "read"} disabled={!v.url} onClick={() => run("read", async () => { const r = await api("/jobs/read-link", "POST", { url: v.url }); setV({ ...v, ...Object.fromEntries(Object.entries(r).filter(([k, x]) => k in E && x)), url: v.url } as typeof E); }, "Page read. Check the details.")}>Read page</Button></div>
        <Field label="Job title"><input required value={v.title} onChange={set("title")} /></Field><Field label="Company"><input required value={v.company} onChange={set("company")} /></Field>
        <Field label="Location"><input value={v.location} onChange={set("location")} /></Field><Field label="Deadline"><input type="date" value={v.deadline ?? ""} onChange={set("deadline")} /></Field>
        <Field label="Application form link" hint="Google Form or company form. Leave empty if it is the same link." className="sm:col-span-2"><input type="url" value={v.apply_url === v.url ? "" : v.apply_url} placeholder="https://forms.gle/…" onChange={set("apply_url")} /></Field>
        <Field label="Description" hint="Paste the full text. The score depends on it." className="sm:col-span-2"><textarea rows={9} value={v.description} onChange={set("description")} /></Field>
        <div className="sm:col-span-2"><Button kind="main" type="submit" busy={busy === "add"}>Add internship</Button></div>
      </form>
    </Dialog>
  );
}
