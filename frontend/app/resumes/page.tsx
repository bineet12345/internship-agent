"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import { api, day, useApi } from "@/lib/api";
import { ROLES } from "@/lib/roles";
import { Button, Check, Dialog, Empty, Field, Loading, Note, PageHead, Panel, Tag, btnClass, cx, useAction, useToast } from "@/components/ui";

const name = (k: string) => ({ cgpa: "CGPA", twelfth: "Class XII score", tenth: "Class X score", linkedin: "LinkedIn", github: "GitHub", leetcode: "LeetCode", languages: "Programming languages", activities: "Extracurricular activities" })[k] ?? (k[0].toUpperCase() + k.slice(1)).replace(/_/g, " ");

export default function Resumes() {
  const { data, error, reload } = useApi<any[]>("/resumes");
  const [review, setReview] = useState<{ id: number; label: string; changes: any[] } | null>(null);
  const [label, setLabel] = useState(""), [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const { run, busy } = useAction();
  const toast = useToast();
  const upload = (f?: File) => f && run("up", async () => {
    const b = new FormData(); b.append("file", f); b.append("label", label);
    const r = await api("/resumes", "POST", b); setLabel(""); await reload();
    if (r.filled_profile) toast("Resume read. Now check your profile and confirm it."); else if (r.changes.length) setReview({ id: r.resume.id, label: r.resume.label, changes: r.changes }); else toast("Resume added. It matches your profile.");
  });
  return (
    <>
      <PageHead title="Resume Manager" text="Keep one version per kind of role. The agent picks the best version for each internship, and you can change its choice." />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Panel title="Your versions" flush>
          {!data ? <Loading error={error} /> : !data.length ? <Empty title="Upload your first resume">It fills your profile, and you check every field before anything uses it.</Empty> : data.map((r) => <Version key={r.id} r={r} reload={reload} compare={async () => { const c = await api(`/resumes/${r.id}/changes`); if (c.length) setReview({ id: r.id, label: r.label, changes: c }); else toast("This resume matches your profile."); }} others={data.filter((x) => x.id !== r.id)} />)}
        </Panel>
        <Panel title="Add a version">
          <div className="space-y-4">
            <Field label="Name" hint="Optional"><input value={label} placeholder="AI agent roles" onChange={(e) => setLabel(e.target.value)} /></Field>
            <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files[0]); }} className={cx("rounded-lg border-2 border-dashed px-4 py-8 text-center", over ? "border-blue bg-blue-wash" : "border-line")}>
              <p className="mb-3 text-soft">Drop a PDF or DOCX here</p><Button kind="main" busy={busy === "up"} onClick={() => input.current?.click()}>Choose file</Button>
              <input ref={input} hidden type="file" accept=".pdf,.docx" onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
            </div>
            <p className="text-sm text-soft">Files are encrypted on this computer.</p>
          </div>
        </Panel>
      </div>
      {review && <Changes {...review} close={() => setReview(null)} />}
    </>
  );
}

function Version({ r, reload, compare, others }: { r: any; reload: () => void; compare: () => void; others: any[] }) {
  const { run } = useAction();
  const [vs, setVs] = useState<any[] | null>(null);
  const patch = (b: object, m: string) => run("p", async () => { await api(`/resumes/${r.id}`, "PATCH", b); reload(); }, m);
  return (
    <article className="border-b border-line px-5 py-4 last:border-0">
      <div className="flex flex-wrap items-center gap-2"><h3 className="text-base">{r.label}</h3>{r.is_default && <Tag tone="blue">Default</Tag>}{r.parsed_by === "ai" && <Tag>Read with AI</Tag>}</div>
      <p className="text-sm text-soft">{r.filename}, added {day(r.created_at)}{r.used > 0 && `, used in ${r.used} application${r.used > 1 ? "s" : ""}`}</p>
      {r.warnings.map((w: string) => <Note key={w} tone="amber" className="mt-3">{w}</Note>)}
      <p className="mt-3 text-sm"><span className="font-semibold">Skills found:</span> {r.skills.join(", ") || "none"}</p>
      <fieldset className="mt-3"><legend className="mb-1.5 text-sm font-semibold">Use this version for</legend><div className="flex flex-wrap gap-2">{ROLES.map(([k, n]) => { const on = r.roles.includes(k); return <button key={k} aria-pressed={on} className={cx("rounded-md border px-2.5 py-1 text-sm font-medium", on ? "border-blue bg-blue-wash" : "border-line text-soft hover:bg-sunk")} onClick={() => patch({ roles: on ? r.roles.filter((x: string) => x !== k) : [...r.roles, k] }, "Saved")}>{n}</button>; })}</div></fieldset>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button onClick={compare}>Compare with profile</Button>
        {others.length > 0 && <select aria-label="Compare with another version" className="!w-auto" value="" onChange={async (e) => setVs(await api(`/resumes/${r.id}/changes?against=${e.target.value}`))}><option value="">Compare with version…</option>{others.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</select>}
        <a className={btnClass()} href={`/api/resumes/${r.id}/file`}>Download</a>{!r.is_default && <Button onClick={() => patch({ is_default: true }, "Default changed")}>Make default</Button>}
        <Button kind="danger" onClick={() => window.confirm(`Remove ${r.label}? Past applications keep their record of it.`) && run("d", async () => { await api(`/resumes/${r.id}`, "DELETE"); reload(); }, "Removed")}>Remove</Button>
      </div>
      <Dialog open={!!vs} onClose={() => setVs(null)} title={`What changed in ${r.label}`} wide>{vs && (vs.length ? vs.map((c) => <div key={c.field} className="border-b border-line py-3 last:border-0"><h3>{name(c.field)}</h3><Diff c={c} /></div>) : <p>No differences found.</p>)}</Dialog>
    </article>
  );
}

const text = (v: any) => (typeof v === "string" ? v : v.title);
function Diff({ c }: { c: any }) {
  if (c.after) return <p className="text-sm break-words">{c.before && <><span className="text-red line-through">{c.before}</span><br /></>}<span className="text-green">{c.after}</span></p>;
  return <div className="space-y-1 text-sm">{c.added.length > 0 && <p><span className="font-semibold text-green">New:</span> {c.added.map(text).join(", ")}</p>}{c.edited.length > 0 && <p><span className="font-semibold text-blue">Reworded:</span> {c.edited.map(text).join(", ")}</p>}{c.removed.length > 0 && <p><span className="font-semibold text-soft">Not in the new one:</span> {c.removed.map(text).join(", ")}</p>}</div>;
}

function Changes({ id, label, changes, close }: { id: number; label: string; changes: any[]; close: () => void }) {
  const [on, setOn] = useState<string[]>(changes.filter((c) => c.after || c.added.length || c.edited.length).map((c) => c.field));
  const [drop, setDrop] = useState(false);
  const { run, busy } = useAction();
  const toast = useToast();
  return (
    <Dialog open onClose={close} title={`Update your profile from ${label}`} wide>
      <p className="mb-3 text-soft">Choose what to copy. Nothing else in your profile changes.</p>
      <ul>{changes.map((c) => <li key={c.field} className="border-b border-line py-3"><Check checked={on.includes(c.field)} onChange={(v) => setOn(v ? [...on, c.field] : on.filter((x) => x !== c.field))} label={name(c.field)} hint={<Diff c={c} />} /></li>)}</ul>
      <div className="mt-4"><Check checked={drop} onChange={setDrop} label="Also remove items the new resume leaves out" hint="Leave this off to keep skills and projects that this version does not mention." /></div>
      <div className="mt-5 flex flex-wrap gap-2"><Button kind="main" disabled={!on.length} busy={busy === "a"} onClick={async () => { if (await run("a", async () => { const r = await api(`/resumes/${id}/apply`, "POST", { fields: on, mode: drop ? "replace" : "merge" }); toast(`Profile updated. ${r.rescored} internship scores recalculated.`); })) close(); }}>Update profile</Button><Button onClick={close}>Keep profile as it is</Button><Link className={btnClass("quiet")} href="/profile/">Open profile</Link></div>
    </Dialog>
  );
}
