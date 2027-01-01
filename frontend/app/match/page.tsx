"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { api, closes, useApi } from "@/lib/api";
import type { Job } from "@/lib/types";
import { JobActions, Requirements, Warnings } from "@/components/job";
import { Button, Empty, Loading, MatchStrip, Note, PageHead, Panel, Recommendation, Score, cx, useAction, useToast } from "@/components/ui";

const PART: Record<string, string> = { required: "Required skills", preferred: "Preferred skills", role: "Kind of role", eligibility: "Eligibility", evidence: "Proof in your work" };

export default function Match() {
  const router = useRouter();
  const id = Number(useSearchParams().get("id")) || null;
  const list = useApi<{ jobs: Job[] }>("/jobs?sort=score");
  const jobs = list.data?.jobs ?? [];
  const current = id ?? jobs[0]?.id ?? null;
  return (
    <>
      <PageHead title="AI Job Matching" text="Each score is added up from your profile by fixed rules, so you can see where every point came from. Change a skill and all scores change with it." />
      <div className="mb-5 flex flex-wrap gap-x-5 gap-y-1 text-sm text-soft"><Key kind="have">You have it</Key><Key kind="related">You know something related</Key><Key kind="missing">Missing</Key></div>
      {!list.data && !current ? <Loading error={list.error} /> : !jobs.length && !id ? <Panel><Empty title="Nothing to rank yet">Run a search on Find Internships, or add one yourself.</Empty></Panel> :
        <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <Panel flush className="overflow-auto xl:max-h-[calc(100dvh-7rem)]">
            <table className="w-full"><thead className="text-sm"><tr className="border-b border-line"><th className="py-2.5 pr-4 pl-5">Match</th><th>Internship</th><th className="hidden sm:table-cell">Skills</th><th className="pr-4">Advice</th></tr></thead>
              <tbody>{jobs.map((j) => <tr key={j.id} className={cx("cursor-pointer border-b border-line last:border-0", j.id === current ? "bg-blue-wash" : "hover:bg-sunk")} onClick={() => router.replace(`/match/?id=${j.id}`, { scroll: false })}><td className="py-3 pr-4 pl-5"><Score value={j.score} /></td><td className="py-3 pr-3"><button className="text-left"><span className="block font-semibold">{j.title}</span><span className="block text-sm text-soft">{j.company}{j.location && `, ${j.location}`}{j.deadline && <span className="text-amber">{` (${closes(j.deadline).toLowerCase()})`}</span>}</span></button></td><td className="hidden pr-4 sm:table-cell"><MatchStrip rows={j.required} /></td><td className="pr-4"><Recommendation value={j.recommendation} /></td></tr>)}</tbody></table>
          </Panel>
          {current && <Why key={current} id={current} changed={list.reload} />}
        </div>}
    </>
  );
}

function Key({ kind, children }: { kind: "have" | "related" | "missing"; children: React.ReactNode }) {
  return <span className="flex items-center gap-2"><span aria-hidden className={cx("h-3 w-5 rounded-[3px] border", kind === "missing" ? "border-soft/50" : "border-blue", kind === "have" && "bg-blue")} style={kind === "related" ? { background: "linear-gradient(to top, var(--blue) 50%, transparent 50%)" } : undefined} />{children}</span>;
}

function Why({ id, changed }: { id: number; changed: () => void }) {
  const { data: j, error, reload } = useApi<Job>(`/jobs/${id}`);
  const { run, busy } = useAction();
  const toast = useToast();
  if (!j?.match) return <Loading error={error} />;
  const all = () => { reload(); changed(); };
  const know = (skill: string) => window.confirm(`Add ${skill} to your profile? Only do this if you could answer interview questions about it.`) && run("k", async () => {
    const p = await api("/profile"); const r = await api("/profile", "PUT", { data: { skills: [...p.data.skills, skill] } }); toast(`${skill} added. ${r.rescored} scores updated.`); all();
  });
  return (
    <Panel>
      <div className="space-y-6">
        <div><h2 className="!text-xl">{j.title}</h2><p className="text-soft">{j.company}</p></div>
        <div className="flex items-end gap-5"><Score value={j.score} big /><div className="flex-1 pb-1.5"><MatchStrip rows={j.match.required} wide /></div><div className="pb-1"><Recommendation value={j.recommendation} /></div></div>
        <Warnings job={j} />
        {j.match.thin && !j.blockers.length && <Note tone="amber">The description names few skills, so this score is a rough guide. Read the listing before deciding.</Note>}
        <table aria-label="Points" className="w-full"><tbody>{j.match.parts.map((p) => <tr key={p.key} className="border-b border-line"><th scope="row" className="py-2 pr-3 font-medium !text-ink">{PART[p.key]}</th><td className="py-2 text-sm text-soft">{p.why}</td><td className="py-2 text-right font-semibold whitespace-nowrap">{p.points} <span className="font-normal text-soft">of {p.max}</span></td></tr>)}</tbody></table>
        {j.match.projects.length > 0 && <p><span className="font-semibold">Mention these:</span> {j.match.projects.join(", ")}</p>}
        <JobActions job={j} changed={all} />
        <Requirements rows={j.match.required} title="Required" know={know} /><Requirements rows={j.match.preferred} title="Preferred" know={know} />
        {j.ai && j.read_by !== "ai" && <Button busy={busy === "ai"} onClick={() => run("ai", async () => { await api(`/jobs/${id}/ai`, "POST"); all(); }, "Description read again with AI")}>Read the description with AI</Button>}
      </div>
    </Panel>
  );
}
