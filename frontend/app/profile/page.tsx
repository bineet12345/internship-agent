"use client";
import { useEffect, useState } from "react";
import { api, useApi } from "@/lib/api";
import { Button, Field, Loading, Note, PageHead, Panel, Tag, TagInput, useAction, useToast } from "@/components/ui";

const SHAPE: Record<string, [string, string][]> = {
  projects: [["title", "Title"], ["dates", "Dates"], ["link", "Link"], ["tech", "Technologies"], ["details", "What you built, one point per line"]],
  experience: [["title", "Role"], ["company", "Organisation"], ["dates", "Dates"], ["details", "What you did, one point per line"]],
};

export default function Profile() {
  const { data: p, error, setData } = useApi<any>("/profile");
  const { data: saved, reload } = useApi<any[]>("/answers");
  const [draft, setDraft] = useState<Record<string, any>>({});
  const { run, busy } = useAction();
  const toast = useToast();
  const dirty = Object.keys(draft).length > 0;
  useEffect(() => { if (!dirty) return; const f = (e: BeforeUnloadEvent) => e.preventDefault(); window.addEventListener("beforeunload", f); return () => window.removeEventListener("beforeunload", f); }, [dirty]);
  if (!p) return <Loading error={error} />;
  const val = (k: string) => draft[k] ?? p.data[k];
  const set = (k: string, v: any) => setDraft({ ...draft, [k]: v });
  const save = () => run("save", async () => { const r = await api("/profile", "PUT", { data: draft }); setData({ ...p, ...r }); setDraft({}); toast(r.rescored ? `Saved. ${r.rescored} internship scores updated.` : "Saved."); });
  const confirm = (keys: string[]) => run("confirm", async () => setData({ ...p, ...(await api("/profile/confirm", "POST", { keys })) }), "Confirmed");
  const mark = (k: string) => (k in draft ? <Tag tone="blue">Not saved</Tag> : p.unconfirmed.includes(k) ? <button type="button" className="text-sm font-semibold text-amber underline" onClick={() => confirm([k])}>Confirm</button> : null);
  const sections = [...new Set(p.fields.map((f: any) => f.section))] as string[];

  const control = (f: any) => {
    const v = val(f.key);
    if (f.kind === "tags") return <TagInput label={f.label} value={v} suggestions={p.skill_names} onChange={(x) => set(f.key, x)} />;
    if (f.kind === "lines") return <textarea aria-label={f.label} rows={Math.max(2, v.length + 1)} value={v.join("\n")} placeholder="One per line" onChange={(e) => set(f.key, e.target.value.split("\n"))} />;
    if (f.kind === "longtext") return <textarea aria-label={f.label} rows={4} value={v} onChange={(e) => set(f.key, e.target.value)} />;
    if (SHAPE[f.key]) return (
      <div className="space-y-4">
        {v.map((item: any, i: number) => (
          <fieldset key={i} className="grid gap-3 rounded-lg bg-sunk p-4 sm:grid-cols-2"><legend className="sr-only">{item.title || f.label}</legend>
            {SHAPE[f.key].map(([k, label]) => <Field key={k} label={label} className={k === "details" || k === "tech" ? "sm:col-span-2" : ""}>{k === "details" ? <textarea rows={4} value={item[k]} onChange={(e) => set(f.key, v.map((x: any, n: number) => (n === i ? { ...x, [k]: e.target.value } : x)))} /> : <input value={item[k] ?? ""} onChange={(e) => set(f.key, v.map((x: any, n: number) => (n === i ? { ...x, [k]: e.target.value } : x)))} />}</Field>)}
            <div className="sm:col-span-2"><Button kind="danger" onClick={() => set(f.key, v.filter((_: any, n: number) => n !== i))}>Remove</Button></div>
          </fieldset>))}
        <Button onClick={() => set(f.key, [...v, Object.fromEntries(SHAPE[f.key].map(([k]) => [k, ""]))])}>{f.key === "projects" ? "Add a project" : "Add experience"}</Button>
      </div>);
    return <input aria-label={f.label} value={v} type={f.key === "email" ? "email" : "text"} onChange={(e) => set(f.key, e.target.value)} />;
  };

  return (
    <>
      <PageHead title="My Profile" text="This is your master profile. Scores, cover letters and form answers all read from it, so one change here updates everything.">{p.unconfirmed.length > 0 && !dirty && <Button kind="main" busy={busy === "confirm"} onClick={() => confirm(p.unconfirmed)}>Confirm all {p.unconfirmed.length} fields</Button>}</PageHead>
      <div className="grid gap-4">
        {p.unconfirmed.length > 0 && <Note tone="amber">{p.unconfirmed.length} fields came from your resume and are waiting for you to check them. Until you confirm a field, the agent marks any answer that uses it for review.</Note>}
        {p.study_hint && <Note tone="blue">{p.study_hint}</Note>}
        {sections.map((s) => (
          <Panel key={s} title={s}>
            <div className={s === "Contact" || s === "Education" ? "grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-3" : "grid gap-6"}>
              {p.fields.filter((f: any) => f.section === s).map((f: any) => <div key={f.key} className="min-w-0"><div className="mb-1 flex items-center justify-between gap-2"><span className="text-sm font-semibold">{f.label}</span>{mark(f.key)}</div>{control(f)}</div>)}
            </div>
            {s === "Skills" && <p className="mt-5 text-sm text-soft">Used for matching, including skills shown in your projects: {p.recognised_skills.join(", ") || "none yet"}</p>}
          </Panel>))}
        <SavedAnswers rows={saved ?? []} reload={reload} />
      </div>
      {dirty && <div className="sticky bottom-4 z-10 mt-5 flex items-center justify-between gap-3 rounded-xl border border-blue bg-panel px-5 py-3 shadow-lg"><span className="font-medium">You have unsaved changes</span><span className="flex gap-2"><Button onClick={() => setDraft({})}>Discard</Button><Button kind="main" busy={busy === "save"} onClick={save}>Save changes</Button></span></div>}
    </>
  );
}

function SavedAnswers({ rows, reload }: { rows: any[]; reload: () => void }) {
  const [q, setQ] = useState(""), [a, setA] = useState("");
  const { run, busy } = useAction();
  return (
    <Panel title="Saved answers">
      <p className="mb-4 max-w-[70ch] text-soft">For questions your profile does not cover, such as when you can start or whether you can relocate. The agent reuses an answer only when a form asks nearly the same question. ID numbers, passwords and bank details are never saved.</p>
      {rows.length > 0 && <ul className="mb-5 border-t border-line">{rows.map((r) => <li key={r.id} className="flex items-start gap-3 border-b border-line py-2.5"><span className="min-w-0 flex-1"><span className="block text-sm text-soft">{r.question}</span><span className="whitespace-pre-line">{r.answer}</span></span><Button kind="danger" onClick={() => run("d", async () => { await api(`/answers/${r.id}`, "DELETE"); reload(); }, "Removed")}>Remove</Button></li>)}</ul>}
      <form className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); run("a", async () => { await api("/answers", "POST", { question: q, answer: a }); setQ(""); setA(""); reload(); }, "Saved"); }}>
        <Field label="Question"><input value={q} required placeholder="When can you start?" onChange={(e) => setQ(e.target.value)} /></Field><Field label="Your answer"><input value={a} required onChange={(e) => setA(e.target.value)} /></Field><Button type="submit" busy={busy === "a"}>Save answer</Button>
      </form>
    </Panel>
  );
}
