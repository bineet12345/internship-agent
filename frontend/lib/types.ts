export type Req = { skill: string; state: "have" | "related" | "missing"; proof: string[] };
export type Job = {
  id: number; title: string; company: string; location: string; work_mode: string; paid: boolean | null; stipend: string; duration: string; deadline: string | null; url: string; apply_url: string; source: string;
  posted_at: string | null; score: number; recommendation: string; dismissed: boolean; required: Req[]; blockers: string[]; missing: string[]; manual_only: string | null; application: { id: number; status: string; agent_state: string } | null;
  description?: string; read_by?: string; ai?: boolean; trust_key?: string | null; best_resume?: { id: number; label: string } | null; similar?: Similar[];
  match?: { parts: { key: string; points: number; max: number; why: string }[]; required: Req[]; preferred: Req[]; projects: string[]; missing: string[]; blockers: string[]; thin: boolean };
};
export type Similar = { id: number; title: string; company: string; applied_at: string };
export type FieldT = { id: string; key: string; label: string; type: string; required: boolean; options: string[]; help: string; answer: { state: "ready" | "review" | "needs_input" | "blank" | "manual"; value: string; source: string; reason: string } };
export type App = {
  id: number; job_id: number; title: string; company: string; location: string; score: number; deadline: string | null; url: string; apply_url: string; status: string; applied_at: string | null; follow_up: string | null; interview_at: string | null;
  notes: string; submitted_by: string; agent_state: string; agent_message: string; resume: { id: number; label: string; warnings: string[] } | null; letter: { id: number; warnings: string[] } | null; updated_at: string; required: Req[];
  plan?: { steps: { fields: FieldT[]; screen: string; problem?: string }[]; more: boolean; prepared_at: string } | null; events?: { at: string; kind: string; message: string }[]; manual_only?: string | null; blocked?: string | null;
  trusted_reasons?: string[] | null; similar?: Similar[]; resumes?: { id: number; label: string }[]; best_resume?: number | null; trust_key?: string | null; never_trust?: boolean; description?: string;
};
export type Letter = { id: number; job_id: number; title: string; company: string; body: string; written_by: string; warnings: string[]; created_at: string; attached?: boolean };
