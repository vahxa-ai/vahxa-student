import React, { useEffect, useState } from "react";
import { format } from "date-fns";
import { BookOpen, CheckCircle2, Cpu, Loader2, RefreshCw, ShieldCheck, ShieldAlert, Users, XCircle, Zap } from "lucide-react";
import { adminApi, collegeApi, apiErrorMessage, type AdminAction } from "../services/api";
import type {
  AdminStudent, AdmissionsGuide, AIEffort, AIModelSettings, AIModelTestResult, AIProvider, StudentStatus,
} from "../types";

const TABS: { key: StudentStatus | "all"; label: string }[] = [
  { key: "awaiting_approval", label: "Awaiting approval" },
  { key: "awaiting_consent", label: "Awaiting consent" },
  { key: "approved", label: "Approved" },
  { key: "suspended", label: "Suspended" },
  { key: "rejected", label: "Rejected" },
  { key: "all", label: "All" },
];

const STATUS_STYLE: Record<StudentStatus, string> = {
  awaiting_consent: "bg-amber-100 text-amber-700",
  awaiting_approval: "bg-indigo-100 text-indigo-700",
  approved: "bg-emerald-100 text-emerald-700",
  suspended: "bg-orange-100 text-orange-700",
  rejected: "bg-rose-100 text-rose-700",
};

const ACTIONS_FOR: Record<StudentStatus, { action: AdminAction; label: string; style: string }[]> = {
  awaiting_approval: [
    { action: "approve", label: "Approve", style: "bg-emerald-600 text-white hover:bg-emerald-700" },
    { action: "reject", label: "Reject", style: "border border-rose-200 text-rose-600 hover:bg-rose-50" },
  ],
  awaiting_consent: [{ action: "reject", label: "Reject", style: "border border-rose-200 text-rose-600 hover:bg-rose-50" }],
  approved: [{ action: "suspend", label: "Suspend", style: "border border-orange-200 text-orange-600 hover:bg-orange-50" }],
  suspended: [{ action: "reinstate", label: "Reinstate", style: "bg-indigo-600 text-white hover:bg-indigo-700" }],
  rejected: [{ action: "reinstate", label: "Reconsider", style: "border border-indigo-200 text-indigo-600 hover:bg-indigo-50" }],
};

const fmt = (d: string | null) => (d ? format(new Date(d + "Z"), "MMM d, yyyy h:mm a") : "—");

const StudentCard: React.FC<{ s: AdminStudent; onChange: (s: AdminStudent) => void }> = ({ s, onChange }) => {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const c = s.consent;

  const act = async (action: AdminAction) => {
    if ((action === "reject" || action === "suspend") &&
        !window.confirm(`${action === "reject" ? "Reject" : "Suspend"} ${s.name}?`)) return;
    setBusy(true); setError(null);
    try { onChange(await adminApi.act(s.id, action, note.trim() || undefined)); setNote(""); }
    catch (err) { setError(apiErrorMessage(err)); }
    finally { setBusy(false); }
  };

  return (
    <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-semibold text-gray-800">{s.name}{s.age ? <span className="text-gray-400 font-normal"> · {s.age}</span> : null}</p>
          <p className="text-xs text-gray-500">{s.email ?? "not signed in yet"}</p>
          <p className="text-xs text-gray-500 mt-0.5">{[s.profile_type === "professional" ? `Professional${s.occupation ? ` (${s.occupation})` : ""}` : null,
            s.grade, s.school, s.location].filter(Boolean).join(" · ") || "—"}</p>
        </div>
        {s.status && <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${STATUS_STYLE[s.status]}`}>
          {s.status.replace("_", " ")}</span>}
      </div>

      {!s.consent_required ? (
      <div className="mt-3 rounded-lg bg-gray-50 border border-gray-100 px-3 py-2.5 text-xs text-gray-600">
        <p className="flex items-center gap-1.5 font-semibold text-gray-700">
          <ShieldCheck size={13} className="text-emerald-500" /> Parental consent: not required (18 or older)
        </p>
      </div>
      ) : (
      <div className="mt-3 rounded-lg bg-gray-50 border border-gray-100 px-3 py-2.5 text-xs text-gray-600 space-y-0.5">
        <p className="flex items-center gap-1.5 font-semibold text-gray-700">
          {c?.status === "granted" ? <ShieldCheck size={13} className="text-emerald-500" /> : <ShieldAlert size={13} className="text-amber-500" />}
          Parental consent: {c ? c.status : "not requested"}
        </p>
        <p>Parent on file: {s.parent_name ?? "—"} &lt;{s.parent_email ?? "—"}&gt;</p>
        {c?.status === "granted" && <>
          <p>Given by <b>{c.parent_full_name}</b> ({c.relationship}) signed in as {c.parent_email}</p>
          <p>On {fmt(c.granted_at)} · IP {c.granted_ip ?? "—"} · wording v{c.consent_version}</p>
        </>}
        {c?.status === "pending" && <p>Requested {fmt(c.requested_at)}</p>}
        {c?.revoked_at && <p>Withdrawn/declined {fmt(c.revoked_at)}</p>}
      </div>
      )}
      {s.status_note && <p className="text-xs text-gray-500 mt-2">Note: {s.status_note}</p>}

      {s.status && ACTIONS_FOR[s.status].length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input className="flex-1 min-w-[10rem] border border-gray-200 rounded-lg px-2.5 py-1.5 text-xs"
            placeholder="Optional note (emailed on reject/suspend)" value={note} onChange={(e) => setNote(e.target.value)} />
          {ACTIONS_FOR[s.status].map(({ action, label, style }) => (
            <button key={action} disabled={busy} onClick={() => act(action)}
              className={`text-xs font-semibold rounded-lg px-3 py-1.5 disabled:opacity-50 transition-colors ${style}`}>
              {label}
            </button>
          ))}
        </div>
      )}
      {error && <p className="text-xs text-red-600 mt-2">{error}</p>}
    </div>
  );
};

const PROVIDER_GROUPS: { provider: AIProvider; title: string; note: string }[] = [
  { provider: "gemma", title: "Gemma", note: "Runs in your Google Cloud project." },
  { provider: "claude-vertex", title: "Claude on Vertex AI", note: "Uses your Google Cloud project; needs Claude quota enabled there." },
  { provider: "claude-api", title: "Claude via Anthropic API", note: "Needs an Anthropic API key on the server." },
];

const EFFORT_HELP: Record<AIEffort, string> = {
  low: "Fastest and cheapest",
  medium: "Balanced (recommended)",
  high: "Most thorough, slowest",
};

/** Which model powers every AI feature (plans, curricula, notes, quizzes, tests, labs, college prep). */
const AIModelAdmin: React.FC = () => {
  const [data, setData] = useState<AIModelSettings | null>(null);
  const [selected, setSelected] = useState<string>("");
  const [effort, setEffort] = useState<AIEffort>("medium");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState<string | null>(null);
  const [tests, setTests] = useState<Record<string, AIModelTestResult>>({});
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const apply = (d: AIModelSettings) => { setData(d); setSelected(d.active); setEffort(d.effort); };
  useEffect(() => { adminApi.aiModel().then(apply).catch((err) => setError(apiErrorMessage(err))); }, []);

  const current = data?.options.find((o) => o.id === selected);
  const isClaude = current ? current.provider !== "gemma" : false;
  const dirty = !!data && (selected !== data.active || effort !== data.effort);

  const save = async () => {
    if (!current) return;
    if (!window.confirm(`Switch every AI feature to ${current.label}?`)) return;
    setSaving(true); setError(null); setSaved(false);
    try { apply(await adminApi.setAiModel(selected, effort)); setSaved(true); }
    catch (err) { setError(apiErrorMessage(err)); }
    finally { setSaving(false); }
  };

  const test = async (id: string) => {
    setTesting(id);
    try {
      const r = await adminApi.testAiModel(id, effort);
      setTests((t) => ({ ...t, [id]: r }));
    } catch (err) {
      setTests((t) => ({ ...t, [id]: { ok: false, latency_ms: null, reply: null, error: apiErrorMessage(err) } }));
    } finally {
      setTesting(null);
    }
  };

  return (
    <section className="mt-10">
      <h2 className="text-lg font-bold text-gray-800 flex items-center gap-2"><Cpu size={18} className="text-indigo-500" /> AI model</h2>
      <p className="text-gray-500 text-sm mt-1 mb-3">
        Used by every AI feature: study plans, curricula, notes, quizzes, sample tests, certification labs and college prep.
        Content already generated is kept; new content uses the model chosen here.
      </p>
      {error && <p className="text-sm text-red-600 mb-3">{error}</p>}
      {!data ? (
        <p className="text-sm text-gray-400 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p>
      ) : (
        <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-5 space-y-5">
          {PROVIDER_GROUPS.map((g) => {
            const opts = data.options.filter((o) => o.provider === g.provider);
            if (!opts.length) return null;
            return (
              <div key={g.provider}>
                <p className="text-sm font-semibold text-gray-700">{g.title}</p>
                <p className="text-xs text-gray-400 mb-2">{g.note}</p>
                <div className="space-y-2">
                  {opts.map((o) => {
                    const t = tests[o.id];
                    return (
                      <label key={o.id}
                        className={`flex items-start gap-3 rounded-lg border px-3 py-2.5 ${
                          selected === o.id ? "border-indigo-400 bg-indigo-50/50" : "border-gray-200"} ${
                          o.available ? "cursor-pointer" : "opacity-60"}`}>
                        <input type="radio" name="ai-model" className="mt-1" checked={selected === o.id}
                          disabled={!o.available} onChange={() => { setSelected(o.id); setSaved(false); }} />
                        <div className="flex-1 min-w-0">
                          <p className="text-sm font-medium text-gray-800">
                            {o.label}
                            {data.active === o.id && (
                              <span className="ml-2 text-[11px] font-medium bg-emerald-100 text-emerald-700 rounded-full px-2 py-0.5">In use</span>
                            )}
                          </p>
                          <p className="text-xs text-gray-500">{o.description}</p>
                          {!o.available && o.unavailable_reason && <p className="text-xs text-amber-600 mt-0.5">{o.unavailable_reason}</p>}
                          {t && (
                            <p className={`text-xs mt-1 flex items-start gap-1 ${t.ok ? "text-emerald-600" : "text-red-600"}`}>
                              {t.ok ? <CheckCircle2 size={12} className="mt-0.5 shrink-0" /> : <XCircle size={12} className="mt-0.5 shrink-0" />}
                              <span className="break-words">
                                {t.ok ? `Working — replied in ${((t.latency_ms ?? 0) / 1000).toFixed(1)}s` : t.error}
                              </span>
                            </p>
                          )}
                        </div>
                        {o.available && (
                          <button type="button" onClick={(e) => { e.preventDefault(); test(o.id); }} disabled={testing !== null}
                            className="shrink-0 inline-flex items-center gap-1 text-xs font-medium border border-gray-200 text-gray-600 rounded-lg px-2.5 py-1 hover:bg-gray-50 disabled:opacity-50">
                            {testing === o.id ? <Loader2 size={12} className="animate-spin" /> : <Zap size={12} />} Test
                          </button>
                        )}
                      </label>
                    );
                  })}
                </div>
              </div>
            );
          })}

          <div className={isClaude ? "" : "opacity-50"}>
            <p className="text-sm font-semibold text-gray-700">Thinking effort <span className="font-normal text-xs text-gray-400">(Claude only)</span></p>
            <div className="flex flex-wrap gap-1.5 mt-2">
              {data.efforts.map((e) => (
                <button key={e} type="button" disabled={!isClaude} onClick={() => { setEffort(e); setSaved(false); }} title={EFFORT_HELP[e]}
                  className={`text-xs font-medium rounded-full px-3 py-1.5 border capitalize ${
                    effort === e ? "bg-indigo-600 text-white border-transparent" : "bg-white text-gray-600 border-gray-200 hover:border-indigo-300"}`}>
                  {e}
                </button>
              ))}
              <span className="text-xs text-gray-400 self-center ml-1">{EFFORT_HELP[effort]}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-1 border-t border-gray-100">
            <button onClick={save} disabled={!dirty || saving || !current?.available}
              className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium bg-indigo-600 text-white rounded-lg px-4 py-2 hover:bg-indigo-700 disabled:opacity-50">
              {saving && <Loader2 size={14} className="animate-spin" />} Save
            </button>
            <p className="mt-3 text-xs text-gray-400">
              {saved ? "Saved — all servers switch within about 30 seconds." :
                data.updated_at ? `Last changed ${fmt(data.updated_at)}${data.updated_by ? ` by ${data.updated_by}` : ""}` :
                "Using the default model."}
            </p>
          </div>
        </div>
      )}
    </section>
  );
};

/** Shared admissions guides (one per country) — admins can regenerate one, e.g. after a process change. */
const GuidesAdmin: React.FC = () => {
  const [guides, setGuides] = useState<AdmissionsGuide[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { collegeApi.adminGuides().then(setGuides).catch((err) => setError(apiErrorMessage(err))); }, []);

  const regenerate = async (g: AdmissionsGuide) => {
    if (!window.confirm(`Rewrite the ${g.country} admissions guide for every student there?`)) return;
    setBusy(g.country); setError(null);
    try {
      const updated = await collegeApi.adminRegenerateGuide(g.country.toLowerCase());
      setGuides((list) => list && list.map((x) => (x.country === g.country ? updated : x)));
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="mt-10">
      <h2 className="text-lg font-bold text-gray-800 flex items-center gap-2"><BookOpen size={18} className="text-indigo-500" /> Admissions guides</h2>
      <p className="text-gray-500 text-sm mt-1 mb-3">Created the first time a student in each country opens College Prep.</p>
      {error && <p className="text-sm text-red-600 mb-3">{error}</p>}
      {!guides ? (
        <p className="text-sm text-gray-400 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p>
      ) : guides.length === 0 ? (
        <p className="text-sm text-gray-500">No guides yet.</p>
      ) : (
        <div className="space-y-2">
          {guides.map((g) => (
            <div key={g.country} className="bg-white rounded-xl border border-gray-100 shadow-sm px-4 py-3 flex flex-wrap items-center gap-3">
              <div className="flex-1 min-w-[12rem]">
                <p className="text-sm font-semibold text-gray-800">{g.country}</p>
                <p className="text-xs text-gray-500">{g.chapters.length} chapters · updated {format(new Date(g.generated_at + "Z"), "MMM d, yyyy")}</p>
              </div>
              <button onClick={() => regenerate(g)} disabled={busy !== null}
                className="inline-flex items-center gap-1.5 text-xs font-medium border border-indigo-200 text-indigo-600 rounded-lg px-3 py-1.5 hover:bg-indigo-50 disabled:opacity-50">
                {busy === g.country ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />} Regenerate
              </button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
};

export const AdminPage: React.FC = () => {
  const [tab, setTab] = useState<StudentStatus | "all">("awaiting_approval");
  const [students, setStudents] = useState<AdminStudent[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setStudents(null);
    adminApi.students(tab === "all" ? undefined : tab).then(setStudents).catch((err) => setError(apiErrorMessage(err)));
  }, [tab]);

  const onChange = (updated: AdminStudent) =>
    setStudents((list) => list && (tab === "all"
      ? list.map((s) => (s.id === updated.id ? updated : s))
      : list.filter((s) => s.id !== updated.id)));

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-4xl">
      <h1 className="text-2xl font-bold text-gray-800 flex items-center gap-2"><Users size={22} className="text-indigo-500" /> Students</h1>
      <p className="text-gray-500 text-sm mt-1 mb-5">Approve students once a parent has consented.</p>
      <div className="flex flex-wrap gap-1.5 mb-5">
        {TABS.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`text-xs font-medium rounded-full px-3 py-1.5 border transition-colors ${
              tab === t.key ? "bg-indigo-600 text-white border-transparent" : "bg-white text-gray-600 border-gray-200 hover:border-indigo-300"}`}>
            {t.label}
          </button>
        ))}
      </div>
      {error && <p className="text-sm text-red-600 mb-4">{error}</p>}
      {!students ? (
        <p className="text-sm text-gray-400 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p>
      ) : students.length === 0 ? (
        <p className="text-sm text-gray-500">No students here.</p>
      ) : (
        <div className="space-y-3">{students.map((s) => <StudentCard key={s.id} s={s} onChange={onChange} />)}</div>
      )}
      <GuidesAdmin />
      <AIModelAdmin />
    </div>
  );
};
