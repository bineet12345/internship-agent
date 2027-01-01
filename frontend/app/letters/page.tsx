"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, useApi, when } from "@/lib/api";
import type { Job, Letter } from "@/lib/types";
import { Button, Empty, Field, Loading, Note, PageHead, Panel, Tag, btnClass, cx, useAction } from "@/components/ui";

const BY: Record<string, string> = { ai: "Written with AI", template: "Standard version", edited: "Your edit" };

export default function Letters() {
  const router = useRouter();
  const jobId = Number(useSearchParams().get("job")) || null;
  const letters = useApi<Letter[]>("/letters");
  const jobs = useApi<{ jobs: Job[] }>("/jobs?sort=score&show=all");
  const job = useApi<Job>(jobId ? `/jobs/${jobId}` : null);
  const mine = (letters.data ?? []).filter((l) => l.job_id === jobId);
  const [pick, setPick] = useState<number | null>(null), [body, setBody] = useState(""), [ask, setAsk] = useState("");
  const { run, busy } = useAction();
  const cur = mine.find((l) => l.id === pick) ?? mine[0];
  useEffect(() => { setBody(cur?.body ?? ""); }, [cur?.id, cur?.body]);
  useEffect(() => { setPick(null); setAsk(""); }, [jobId]);
  const write = () => run("write", async () => { const l = await api<Letter>(`/jobs/${jobId}/letter`, "POST", { instruction: ask }); await letters.reload(); setPick(l.id); setAsk(""); });
  const go = (n: number) => router.replace(`/letters/?job=${n}`, { scroll: false });
  const withLetters = [...new Map((letters.data ?? []).map((l) => [l.job_id, l])).values()];
  const words = body.trim() ? body.trim().split(/\s+/).length : 0;
  return (
    <>
      <PageHead title="Cover Letter Generator" text="Letters use only what is in your profile. Anything that is not there gets flagged before you send it." />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,18rem)_minmax(0,1fr)]">
        <Panel title="Internship"><select aria-label="Internship" value={jobId ?? ""} onChange={(e) => e.target.value && go(Number(e.target.value))}><option value="">Choose an internship</option>{jobs.data?.jobs.map((j) => <option key={j.id} value={j.id}>{j.score}% {j.title}, {j.company}</option>)}</select>
          {withLetters.length > 0 && <><h3 className="mt-5 mb-1 text-sm">Letters you have</h3><ul>{withLetters.map((l) => <li key={l.job_id}><button onClick={() => go(l.job_id)} className={cx("w-full rounded px-2 py-1.5 text-left text-sm", l.job_id === jobId ? "bg-blue-wash font-semibold" : "hover:bg-sunk")}>{l.title}, {l.company}</button></li>)}</ul></>}</Panel>
        {!jobId ? <Panel><Empty title="Choose an internship">The letter is written for one role at a time.</Empty></Panel> : !job.data || !letters.data ? <Loading error={job.error || letters.error} /> :
          <Panel title={`${job.data.title}, ${job.data.company}`} action={mine.length > 1 ? <select aria-label="Version" className="!w-auto" value={cur?.id} onChange={(e) => setPick(Number(e.target.value))}>{mine.map((l, i) => <option key={l.id} value={l.id}>Version {mine.length - i}, {BY[l.written_by].toLowerCase()}</option>)}</select> : undefined}>
            {!cur ? <div className="py-8 text-center"><p className="mb-4 text-soft">{job.data.ai ? "AI writes the first draft from the description and your profile." : "No AI key is set, so the letter is assembled from your own project descriptions."}</p><Button kind="main" busy={busy === "write"} onClick={write}>Write cover letter</Button></div> : <div className="grid gap-4">
              <div className="flex flex-wrap items-center gap-2 text-sm text-soft"><Tag>{BY[cur.written_by]}</Tag>{cur.attached && <Tag tone="green">Attached to application</Tag>}<span>{when(cur.created_at)}, {words} words</span></div>
              {body === cur.body && cur.warnings.length > 0 && <Note tone="amber"><strong>Check before sending</strong><ul className="mt-1 list-disc pl-5">{cur.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Note>}
              <textarea aria-label="Cover letter" className="!px-6 !py-5 leading-relaxed" rows={20} value={body} onChange={(e) => setBody(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                {body !== cur.body && <Button kind="main" busy={busy === "save"} onClick={() => run("save", async () => { const l = await api<Letter>(`/letters/${cur.id}`, "PUT", { body }); await letters.reload(); setPick(l.id); }, "Saved as a new version")}>Save edit</Button>}
                {!cur.attached && <Button kind={body === cur.body ? "main" : "plain"} disabled={body !== cur.body} onClick={() => run("att", async () => { await api(`/letters/${cur.id}/attach`, "POST"); letters.reload(); }, "Attached to your application")}>Attach to application</Button>}
                <a className={btnClass()} href={`/api/letters/${cur.id}/pdf`}>Download PDF</a><Button onClick={() => navigator.clipboard.writeText(body)}>Copy</Button>
              </div>
              <form className="flex flex-wrap items-end gap-2 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); write(); }}><Field label="Write it again" hint={job.data.ai ? undefined : "Instructions need an AI key. Without one you get the standard version."} className="min-w-60 flex-1"><input value={ask} disabled={!job.data.ai} maxLength={400} placeholder="Shorter, and lead with the voice agent work" onChange={(e) => setAsk(e.target.value)} /></Field><Button type="submit" busy={busy === "write"}>Regenerate</Button></form>
            </div>}
          </Panel>}
      </div>
    </>
  );
}
