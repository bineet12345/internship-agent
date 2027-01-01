"use client";
import { useEffect, useState } from "react";
import { api, useApi } from "@/lib/api";
import { Button, Check, Field, Loading, Note, PageHead, Panel, Tag, TagInput, useAction } from "@/components/ui";
import { ROLES } from "@/lib/roles";

export default function Settings() {
  const { data, error, setData } = useApi<any>("/settings");
  const [s, set] = useState<any>(null), [boards, setBoards] = useState(""), [perm, setPerm] = useState("");
  const [pw, setPw] = useState({ current: "", password: "" });
  const { run, busy } = useAction();
  useEffect(() => { if (data) { set(data); setBoards(data.search.boards.join("\n")); } }, [data]);
  useEffect(() => setPerm("Notification" in window ? Notification.permission : "unsupported"), []);
  if (!s) return <Loading error={error} />;
  const up = (g: string, k: string) => (v: any) => set({ ...s, [g]: { ...s[g], [k]: v } });
  const num = (g: string, k: string) => ({ type: "number", value: s[g][k], onChange: (e: any) => up(g, k)(e.target.value === "" ? "" : Number(e.target.value)) });
  const save = (g: string, extra = {}) => run(g, async () => setData(await api("/settings", "PUT", { [g]: { ...s[g], ...extra } })), "Saved");
  const Save = ({ g, extra }: { g: string; extra?: object }) => <div className="mt-5"><Button kind="main" busy={busy === g} onClick={() => save(g, extra)}>Save</Button></div>;
  const c = s.connections, a = s.automation;
  return (
    <>
      <PageHead title="Settings" />
      <div className="grid gap-6">
        <Panel title="What to search for"><div className="grid gap-5">
          <div><span className="mb-1 block text-sm font-semibold">Roles</span><TagInput label="Roles" value={s.search.roles} onChange={up("search", "roles")} /></div>
          <div><span className="mb-1 block text-sm font-semibold">Locations</span><TagInput label="Locations" value={s.search.locations} suggestions={["India", "Remote", "Bengaluru", "Hyderabad", "Pune", "Mumbai", "Gurugram", "Bhubaneswar"]} onChange={up("search", "locations")} /><p className="mt-1 text-sm text-soft">India covers Indian cities. Remote covers remote roles open to India or worldwide.</p></div>
          <Field label="Ignore listings older than (days)" className="sm:w-64"><input {...num("search", "max_age_days")} min={7} max={365} /></Field>
          <Check checked={s.search.internships_only} onChange={up("search", "internships_only")} label="Internships only" hint="Turn off to include full-time jobs, for example in your final year." />
          <Check checked={s.search.himalayas} onChange={up("search", "himalayas")} label="Himalayas" hint="Remote internships open to India. No key needed." />
          <Check checked={s.search.adzuna} onChange={up("search", "adzuna")} label="Adzuna India" hint={c.adzuna ? "Key found." : "Needs a free key in backend/.env. The guide explains how."} />
          <Check checked={s.search.arbeitnow} onChange={up("search", "arbeitnow")} label="Arbeitnow" hint="Mostly Europe, with some remote roles." />
          <Field label={`Company career boards (${boards.split("\n").filter((x) => x.trim()).length})`} hint="One per line. Paste the address of any careers page on job-boards.greenhouse.io, jobs.lever.co or jobs.ashbyhq.com."><textarea rows={8} className="font-mono !text-[13px]" value={boards} onChange={(e) => setBoards(e.target.value)} /></Field></div>
          <Save g="search" extra={{ boards: boards.split("\n").filter((x) => x.trim()) }} /></Panel>

        <Panel title="Schedule and reminders"><div className="grid gap-5 sm:grid-cols-2">
          <Field label="Search automatically"><select value={s.schedule.search_every_hours} onChange={(e) => up("schedule", "search_every_hours")(Number(e.target.value))}>{[[0, "Only when I press Search"], [6, "Every 6 hours"], [12, "Every 12 hours"], [24, "Daily"], [72, "Every 3 days"], [168, "Weekly"]].map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></Field>
          <Field label="Tell me about matches from (%)"><input {...num("schedule", "min_notify_score")} min={0} max={100} /></Field>
          <Field label="Deadline reminder (days before)"><input {...num("schedule", "deadline_days")} min={1} max={30} /></Field>
          <Field label="Follow up after applying (days)"><input {...num("schedule", "follow_up_days")} min={1} max={60} /></Field>
          <Check checked={s.schedule.notify_matches} onChange={up("schedule", "notify_matches")} label="Notify me about new strong matches" /><Check checked={s.schedule.weekly_summary} onChange={up("schedule", "weekly_summary")} label="Weekly summary" />
          <Check checked={s.schedule.email} disabled={!c.email} onChange={up("schedule", "email")} label="Also send notifications by email" hint={c.email ? undefined : "Add your email settings to backend/.env first."} />
          <div className="flex flex-wrap items-center gap-2">{perm === "default" && <Button onClick={() => Notification.requestPermission().then(setPerm)}>Allow desktop notifications</Button>}{perm === "granted" && <Tag tone="green">Desktop notifications on</Tag>}{c.email && <Button onClick={() => run("mail", () => api("/settings/test-email", "POST"), "Test email sent")}>Send test email</Button>}</div></div>
          <p className="mt-4 text-sm text-soft">Searches and reminders run while the app is open. After your laptop has been off, it catches up within a minute of starting.</p><Save g="schedule" /></Panel>

        <Panel title="Application automation"><div className="grid gap-5">
          <Check checked={a.show_browser} onChange={up("automation", "show_browser")} label="Show the browser while the agent works" hint="Turn off to work in the background. Finish in browser always opens a window." />
          <Check checked={a.auto_prepare} onChange={up("automation", "auto_prepare")} label="Prepare the best new matches after each search" hint="Fills the forms and writes the letters, then waits for your approval." />
          {a.auto_prepare && <div className="grid gap-4 sm:grid-cols-2 sm:pl-8"><Field label="Lowest match (%)"><input {...num("automation", "auto_prepare_min")} min={50} max={100} /></Field><Field label="Most per day"><input {...num("automation", "auto_prepare_daily")} min={1} max={10} /></Field></div>}
          <div className="rounded-lg border border-line p-5">
            <Check checked={a.trusted_enabled} onChange={(v) => (!v || window.confirm("Trusted Auto Apply sends applications without asking you each time, within the limits below. Turn it on?")) && up("automation", "trusted_enabled")(v)} label="Trusted Auto Apply" hint="Off by default. When on, it sends without asking only if every rule below is met." />
            {a.trusted_enabled && <div className="mt-5 grid gap-5">
              <Field label="Trusted sites" hint="One per line, for example jobs.lever.co/cred or careers.example.com. Google Forms, LinkedIn and similar sites cannot be added."><textarea rows={3} value={a.trusted_sites.join("\n")} onChange={(e) => up("automation", "trusted_sites")(e.target.value.split("\n"))} /></Field>
              <fieldset><legend className="mb-2 text-sm font-semibold">Kinds of role</legend><div className="flex flex-wrap gap-x-5 gap-y-2">{ROLES.map(([k, n]) => <Check key={k} checked={a.trusted_roles.includes(k)} onChange={(v) => up("automation", "trusted_roles")(v ? [...a.trusted_roles, k] : a.trusted_roles.filter((x: string) => x !== k))} label={n} />)}</div></fieldset>
              <div className="grid gap-4 sm:grid-cols-2"><Field label="Lowest match (%)"><input {...num("automation", "trusted_min_score")} min={60} max={100} /></Field><Field label="Most sent in 24 hours"><input {...num("automation", "trusted_daily_limit")} min={1} max={10} /></Field></div>
              <Note>It also requires that you have approved and sent at least one application on that site before, that every answer comes from confirmed details, that there is no eligibility problem, and that you have not applied for a similar role there. It works on applications prepared by the setting above.</Note></div>}
          </div></div><Save g="automation" /></Panel>

        <Panel title="Connections"><dl className="grid gap-4">
          <div className="flex flex-wrap items-center gap-3"><dt className="w-40 font-semibold">AI</dt><dd className="flex flex-wrap items-center gap-3">{c.ai.provider ? <><Tag tone="green">Key found</Tag>{c.ai.model}<Button busy={busy === "ai"} onClick={() => run("ai", () => api("/settings/test-ai", "POST"), "The AI connection works")}>Test</Button></> : <><Tag>Not set</Tag><span className="text-soft">The app works without it. Add a Claude or Groq key in backend/.env for better letters and drafted answers.</span></>}</dd></div>
          <div className="flex items-center gap-3"><dt className="w-40 font-semibold">Adzuna India</dt><dd><Tag tone={c.adzuna ? "green" : "grey"}>{c.adzuna ? "Key found" : "Not set"}</Tag></dd></div><div className="flex items-center gap-3"><dt className="w-40 font-semibold">Email</dt><dd><Tag tone={c.email ? "green" : "grey"}>{c.email ? "Set up" : "Not set"}</Tag></dd></div><div className="flex items-center gap-3"><dt className="w-40 font-semibold">Agent browser</dt><dd>{c.browser === "chrome" ? "Your installed Chrome" : "Built-in Chromium"}</dd></div></dl></Panel>

        <Panel title="Password"><form className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); run("pw", async () => { await api("/auth/password", "POST", pw); setPw({ current: "", password: "" }); }, "Password changed"); }}><Field label="Current password"><input type="password" required autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field><Field label="New password"><input type="password" required minLength={8} autoComplete="new-password" value={pw.password} onChange={(e) => setPw({ ...pw, password: e.target.value })} /></Field><Button type="submit" busy={busy === "pw"}>Change password</Button></form></Panel>
      </div>
    </>
  );
}
