"use client";
import Link from "next/link";
import { closes, day, useApi } from "@/lib/api";
import { Empty, Loading, MatchStrip, PageHead, Panel, Recommendation, Score, btnClass, cx } from "@/components/ui";

const COUNTS: [string, string, string][] = [["found", "Internships found", "/find/"], ["shortlisted", "Shortlisted", "/tracker/?status=Shortlisted"], ["prepared", "Prepared", "/apply/"], ["pending", "Waiting for approval", "/tracker/?status=Awaiting Approval"],
  ["submitted", "Submitted", "/tracker/"], ["interviews", "Interviews", "/tracker/?status=Interview"], ["rejected", "Rejections", "/tracker/?status=Rejected"], ["offers", "Offers", "/tracker/?status=Selected"]];
const DO: Record<string, string> = { review: "Review and approve", needs_input: "Answer questions", needs_you: "Finish in browser", handoff: "Mark the result", unconfirmed: "Check the result" };

export default function Dashboard() {
  const { data: d, error } = useApi<any>("/dashboard", 15000);
  if (!d) return <Loading error={error} />;
  const steps = [["resume", "Upload your resume", "/resumes/"], ["confirmed", "Check and confirm your profile", "/profile/"], ["searched", "Run your first search", "/find/"]].filter(([k]) => !d.setup[k]);
  return (
    <>
      <PageHead title={d.name ? `Hello, ${d.name}` : "Welcome"}>{!steps.length && <Link className={btnClass("main")} href="/find/">Find internships</Link>}</PageHead>
      {steps.length > 0 && <Panel title="Get started" className="mb-6" flush>
        <ol>{[["resume", "Upload your resume", "/resumes/"], ["confirmed", "Check and confirm your profile", "/profile/"], ["searched", "Run your first search", "/find/"]].map(([k, t, h], i) => {
          const next = steps[0][0] === k;
          return <li key={k} className="flex items-center gap-4 border-b border-line px-5 py-3.5 last:border-0"><span className={cx("grid size-7 place-items-center rounded-full text-sm font-bold", d.setup[k] ? "bg-green-wash text-green" : next ? "bg-blue text-blue-ink" : "bg-sunk text-soft")}>{d.setup[k] ? "✓" : i + 1}</span><span className={cx("flex-1", d.setup[k] && "text-soft")}>{t}</span>{next && <Link className={btnClass("main")} href={h}>Start</Link>}</li>;
        })}</ol></Panel>}

      <dl className="mb-6 grid grid-cols-2 overflow-hidden rounded-xl border border-line bg-panel sm:grid-cols-4 xl:grid-cols-8">
        {COUNTS.map(([k, label, href]) => <Link key={k} href={href} className="-mr-px -mb-px flex flex-col-reverse justify-end border-r border-b border-line px-4 py-3.5 hover:bg-sunk"><dt className="text-sm text-soft">{label}</dt><dd className={cx("text-2xl font-bold", !d.counts[k] && "text-soft")}>{d.counts[k]}</dd></Link>)}
      </dl>

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="grid gap-6">
          {d.attention.length > 0 && <Panel title="Needs you" flush>{d.attention.map((a: any) => (
            <Link key={a.id} href={`/apply/?id=${a.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-5 py-3.5 last:border-0 hover:bg-sunk"><span className="min-w-0 flex-1 basis-64"><span className="block font-semibold">{a.title}, {a.company}</span><span className="text-sm text-soft">{a.message}</span></span><span className={btnClass(a.state === "review" ? "main" : "plain")}>{DO[a.state]}</span></Link>))}</Panel>}
          <Panel title="Best matches you have not started" flush action={<Link className="text-sm font-semibold text-blue" href="/match/">See all</Link>}>
            {d.top.length ? d.top.map((j: any) => (
              <Link key={j.id} href={`/match/?id=${j.id}`} className="grid grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-x-3 gap-y-2 border-b border-line px-5 py-3.5 last:border-0 hover:bg-sunk sm:grid-cols-[3.5rem_minmax(0,1fr)_7rem_7.5rem]"><Score value={j.score} /><span className="min-w-0"><span className="block font-semibold">{j.title}</span><span className="block text-sm text-soft">{j.company}{j.location && `, ${j.location}`}</span></span><span className="col-start-2 sm:col-start-auto"><MatchStrip rows={j.required} /></span><span className="col-start-2 sm:col-start-auto"><Recommendation value={j.recommendation} /></span></Link>))
              : <Empty title="No internships yet">Search for internships, or add one you found yourself.</Empty>}
          </Panel>
        </div>
        <div className="grid gap-6">
          <Panel title="Closing soon" flush>{d.closing.length ? d.closing.map((j: any) => <Link key={j.id} href={j.application_id ? `/apply/?id=${j.application_id}` : `/find/?id=${j.id}`} className="flex justify-between gap-3 border-b border-line px-5 py-3 last:border-0 hover:bg-sunk"><span className="min-w-0"><span className="block font-medium">{j.title}</span><span className="text-sm text-soft">{j.company}</span></span><span className="text-sm font-semibold whitespace-nowrap text-amber">{closes(j.deadline)}</span></Link>) : <p className="px-5 py-4 text-soft">No good match closes in the next 10 days.</p>}</Panel>
          <Panel title="Follow-ups" flush>{d.follow_ups.length ? d.follow_ups.map((f: any) => <Link key={f.id} href={`/tracker/?id=${f.id}`} className="flex justify-between gap-3 border-b border-line px-5 py-3 last:border-0 hover:bg-sunk"><span>{f.title}, {f.company}</span><span className="text-sm whitespace-nowrap text-soft">{day(f.date)}</span></Link>) : <p className="px-5 py-4 text-soft">A follow-up date is set when you apply.</p>}</Panel>
          {d.gaps.length > 0 && <Panel title="Skills employers ask for that you lack"><ul className="space-y-2.5">{d.gaps.map((g: any) => <li key={g.skill} className="grid grid-cols-[9rem_minmax(0,1fr)_auto] items-center gap-3"><span className="font-medium">{g.skill}</span><span className="h-2.5 rounded bg-sunk"><span className="block h-full rounded bg-blue" style={{ width: `${(100 * g.jobs) / d.gaps[0].jobs}%` }} /></span><span className="text-sm text-soft">{g.jobs}</span></li>)}</ul><p className="mt-3 text-sm text-soft">Number of reasonable matches that ask for each one. Learned it? Add it in My Profile and every score updates.</p></Panel>}
        </div>
      </div>
    </>
  );
}
