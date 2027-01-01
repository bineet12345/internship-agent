"use client";
import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error { constructor(message: string, public status: number) { super(message); } }

export async function api<T = any>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  let r: Response;
  try {
    r = await fetch("/api" + path, { method, headers: { "X-Requested-With": "internship-agent", ...(body && !form ? { "Content-Type": "application/json" } : {}) }, body: form ? body : body ? JSON.stringify(body) : undefined });
  } catch {
    throw new ApiError("The app is not running. Start it again with start.bat, then reload this page.", 0);
  }
  if (r.status === 401 && !path.startsWith("/auth")) window.dispatchEvent(new Event("signed-out"));
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(typeof data.detail === "string" ? data.detail : "Something went wrong. Try again.", r.status);
  return data;
}

/** Loads a path, reloads on request, and optionally repeats every `every` ms. */
export function useApi<T = any>(path: string | null, every = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const live = useRef(path);
  live.current = path;
  const reload = useCallback(async () => {
    if (!path) return;
    try { const d = await api<T>(path); if (live.current === path) { setData(d); setError(""); } }
    catch (e) { if (live.current === path) setError((e as Error).message); }
  }, [path]);
  useEffect(() => { setData(null); setError(""); reload(); }, [reload]);
  useEffect(() => { if (!every) return; const t = setInterval(() => { if (!document.hidden) reload(); }, every); return () => clearInterval(t); }, [every, reload]);
  return { data, error, reload, setData };
}

const utc = (s: string) => new Date(/T/.test(s) && !/[Z+]/.test(s.slice(10)) ? s + "Z" : s);
export const day = (s?: string | null) => (s ? (s.length === 10 ? new Date(s + "T00:00") : utc(s)).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "");
export const when = (s?: string | null) => (s ? utc(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "");
export const localInput = (s?: string | null) => { if (!s) return ""; const d = utc(s); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
export const daysLeft = (s?: string | null) => { if (!s) return null; const t = new Date(); t.setHours(0, 0, 0, 0); return Math.round((new Date(s + "T00:00").getTime() - t.getTime()) / 864e5); };
export const closes = (s?: string | null) => { const n = daysLeft(s); return n === null ? "" : n < 0 ? "Closed" : n === 0 ? "Closes today" : n === 1 ? "Closes tomorrow" : n <= 14 ? `Closes in ${n} days` : `Closes ${day(s)}`; };
export const STATUSES = ["Discovered", "Shortlisted", "Ready to Apply", "Awaiting Approval", "Applied", "Assessment", "Interview", "Selected", "Rejected"];
