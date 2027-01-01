"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, useApi, when } from "@/lib/api";
import { Button, Field, Loading, Note, ToastHost, cx, useAction } from "./ui";

const PAGES = [["/", "Dashboard"], ["/profile/", "My Profile"], ["/resumes/", "Resume Manager"], ["/find/", "Find Internships"], ["/match/", "AI Job Matching"], ["/apply/", "Application Automation"], ["/letters/", "Cover Letter Generator"], ["/tracker/", "Application Tracker"], ["/settings/", "Settings"]];

export function Shell({ children }: { children: React.ReactNode }) {
  return <ToastHost><Gate>{children}</Gate></ToastHost>;
}

function Gate({ children }: { children: React.ReactNode }) {
  const { data, error, reload } = useApi<{ setup: boolean; signed_in: boolean }>("/auth/state");
  useEffect(() => { window.addEventListener("signed-out", reload); return () => window.removeEventListener("signed-out", reload); }, [reload]);
  if (!data) return <div className="mx-auto max-w-md p-10"><Loading error={error} /></div>;
  if (!data.signed_in) return <SignIn first={!data.setup} done={reload} />;
  return <Frame signOut={() => api("/auth/logout", "POST").then(reload)}>{children}</Frame>;
}

function SignIn({ first, done }: { first: boolean; done: () => void }) {
  const [pw, setPw] = useState(""), [again, setAgain] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const go = async (e: React.FormEvent) => {
    e.preventDefault();
    if (first && pw !== again) return setError("The two passwords are different.");
    setBusy(true); setError("");
    try { await api(first ? "/auth/setup" : "/auth/login", "POST", { password: pw }); done(); } catch (x) { setError((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <main className="grid min-h-dvh place-items-center bg-rail p-5">
      <form onSubmit={go} className="w-full max-w-sm space-y-4 rounded-xl bg-panel p-7">
        <h1>{first ? "Set up your internship agent" : "Sign in"}</h1>
        <p className="text-soft">{first ? "Choose a password. Your profile and resumes stay encrypted on this computer." : "Enter the password you chose for this app."}</p>
        <Field label="Password" hint={first ? "At least 8 characters. There is no reset, so keep it somewhere safe." : undefined}><input type="password" required minLength={8} autoFocus autoComplete={first ? "new-password" : "current-password"} value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
        {first && <Field label="Repeat password"><input type="password" required autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} /></Field>}
        {error && <Note tone="red">{error}</Note>}
        <Button kind="main" type="submit" busy={busy} className="w-full">{first ? "Create password" : "Sign in"}</Button>
      </form>
    </main>
  );
}

type Status = { paused: boolean; trusted: boolean; working_on: number | null; waiting: number; searching: boolean; unread: number; approvals: number };

function Frame({ children, signOut }: { children: React.ReactNode; signOut: () => void }) {
  const path = usePathname();
  const { data: s, error, reload } = useApi<Status>("/status", 4000);
  const { run, busy } = useAction();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);
  const theme = () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = t; try { localStorage.setItem("theme", t); } catch {} };
  const state = !s ? "" : s.paused ? "Automation paused" : s.working_on ? "Filling a form" + (s.waiting ? `, ${s.waiting} waiting` : "") : s.searching ? "Searching for internships" : "Automation ready";
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[236px_minmax(0,1fr)]">
      <aside className={cx("bg-rail text-rail-ink lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col", open ? "block" : "hidden")}>
        <p className="hidden px-5 pt-6 pb-4 text-lg font-bold text-white lg:block">Internship agent</p>
        <nav aria-label="Main" className="flex-1 px-3 py-3 lg:py-0">
          {PAGES.map(([href, name]) => {
            const on = href === "/" ? path === "/" : path.startsWith(href.slice(0, -1));
            return <Link key={href} href={href} aria-current={on ? "page" : undefined} className={cx("mb-0.5 flex items-center justify-between rounded-md px-3 py-2 font-medium", on ? "bg-white/15 text-white" : "hover:bg-white/8 hover:text-white")}>{name}{href === "/apply/" && !!s?.approvals && <span className="rounded bg-white px-1.5 text-[13px] font-bold text-[#12275a]" title="Waiting for your approval">{s.approvals}</span>}</Link>;
          })}
        </nav>
        <div className="flex gap-4 px-6 py-4 text-sm"><button className="hover:text-white" onClick={theme}>Light or dark</button><button className="hover:text-white" onClick={signOut}>Sign out</button></div>
      </aside>
      <div className="min-w-0">
        <div className="sticky top-0 z-20 flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-page/95 px-4 py-2.5 backdrop-blur sm:px-7">
          <Button className="lg:hidden" aria-expanded={open} onClick={() => setOpen(!open)}>Menu</Button>
          <p role="status" className="flex items-center gap-2 text-sm font-medium"><span aria-hidden className={cx("size-2.5 rounded-full", s?.paused ? "bg-amber" : s?.working_on || s?.searching ? "animate-pulse bg-blue" : "bg-green")} />{error || state}</p>
          <div className="ml-auto flex items-center gap-2">
            {s && <Button kind={s.paused ? "main" : "plain"} busy={busy === "pause"} onClick={() => run("pause", async () => { await api("/pause", "POST", { paused: !s.paused }); await reload(); }, s.paused ? "Automation resumed" : "Everything stopped. Nothing will be searched, filled or sent.")}>{s.paused ? "Resume" : s.working_on ? "Stop now" : "Pause"}</Button>}
            <Bell unread={s?.unread ?? 0} changed={reload} />
          </div>
        </div>
        <main className="mx-auto overflow-x-clip max-w-[1320px] px-4 py-7 sm:px-7"><Suspense fallback={<Loading />}>{children}</Suspense></main>
      </div>
    </div>
  );
}

function Bell({ unread, changed }: { unread: number; changed: () => void }) {
  const [open, setOpen] = useState(false);
  const { data } = useApi<any[]>(open ? "/notifications" : null);
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  const last = useRef(unread);
  useEffect(() => {  // desktop notification while the tab is open, only if you allowed it in Settings
    if (unread > last.current && "Notification" in window && Notification.permission === "granted") api<any[]>("/notifications").then((n) => n[0] && new Notification(n[0].title, { body: n[0].body })).catch(() => {});
    last.current = unread;
  }, [unread]);
  useEffect(() => { if (!open) return; const f = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false); }; document.addEventListener("mousedown", f); document.addEventListener("keydown", f); return () => { document.removeEventListener("mousedown", f); document.removeEventListener("keydown", f); }; }, [open]);
  return (
    <div ref={box} className="relative">
      <Button aria-expanded={open} onClick={() => { setOpen(!open); if (!open && unread) setTimeout(() => api("/notifications/read", "POST").then(changed), 800); }}>Notifications{unread > 0 && <span className="rounded bg-blue px-1.5 text-[13px] text-blue-ink">{unread}</span>}</Button>
      {open && <div className="absolute right-0 mt-2 max-h-[70dvh] w-[min(26rem,calc(100vw-2rem))] overflow-auto rounded-xl border border-line bg-panel shadow-xl">
        {!data ? <Loading /> : !data.length ? <p className="p-5 text-soft">New matches, deadlines and approvals will appear here.</p> : data.map((n) => (
          <button key={n.id} className="block w-full border-b border-line px-4 py-3 text-left last:border-0 hover:bg-sunk" onClick={() => { setOpen(false); if (n.link) router.push(n.link); }}>
            <span className={cx("block", !n.read && "font-semibold")}>{n.title}</span>{n.body && <span className="block text-sm whitespace-pre-line text-soft">{n.body}</span>}<span className="text-[13px] text-soft">{when(n.created_at)}</span>
          </button>))}
      </div>}
    </div>
  );
}
