import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { differenceInDays, format, parseISO } from "date-fns";
import { Award, Calendar, ChevronRight, FileCheck2, Loader2, Plus, Trash2, X } from "lucide-react";
import { subjectApi, apiErrorMessage } from "../services/api";
import type { Subject } from "../types";

const inputCls =
  "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500";

const BLANK = { name: "", provider: "", exam_code: "", exam_date: "", notes: "" };

const examLabel = (date: string | null) => {
  if (!date) return null;
  const days = differenceInDays(parseISO(date), new Date(new Date().toDateString()));
  const when = format(parseISO(date), "MMM d, yyyy");
  if (days < 0) return { text: `Exam was ${when}`, cls: "text-gray-400" };
  if (days === 0) return { text: "Exam today", cls: "text-rose-600 font-semibold" };
  return { text: `Exam ${when} · ${days} day${days === 1 ? "" : "s"} to go`, cls: days <= 14 ? "text-rose-600" : "text-gray-500" };
};

export const CertificationsPage: React.FC = () => {
  const [certs, setCerts] = useState<Subject[] | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(BLANK);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    subjectApi.list()
      .then((all) => setCerts(all.filter((s) => s.kind === "certification")))
      .catch((err) => setError(apiErrorMessage(err)));
  }, []);

  const set = (k: keyof typeof BLANK, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const created = await subjectApi.create({
        name: form.name.trim(), kind: "certification",
        provider: form.provider.trim() || null, exam_code: form.exam_code.trim() || null,
        exam_date: form.exam_date || null, notes: form.notes.trim() || null,
      });
      setCerts((c) => [...(c ?? []), created]);
      setForm(BLANK);
      setShowForm(false);
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (cert: Subject) => {
    if (!window.confirm(`Delete ${cert.name}? Its study materials, quiz results and uploaded specification will be removed.`)) return;
    setDeletingId(cert.id);
    try {
      await subjectApi.delete(cert.id);
      setCerts((c) => c && c.filter((x) => x.id !== cert.id));
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-4xl mx-auto">
      <div className="flex items-start justify-between gap-3 mb-6 flex-wrap">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-teal-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-indigo-200 flex-shrink-0">
            <Award size={18} className="text-white" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-gray-800">Certifications</h1>
            <p className="text-gray-400 text-xs mt-0.5">
              Exam domains, study notes, architecture diagrams, sample implementations, labs and practice exams
            </p>
          </div>
        </div>
        {!showForm && (
          <button onClick={() => setShowForm(true)}
            className="flex items-center gap-1.5 bg-indigo-600 text-white rounded-lg px-3.5 py-2 text-sm font-semibold hover:bg-indigo-700">
            <Plus size={15} /> Add certification
          </button>
        )}
      </div>

      {showForm && (
        <form onSubmit={add} className="bg-white rounded-xl shadow-sm border border-gray-100 p-5 mb-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-gray-700">New certification</h2>
            <button type="button" onClick={() => { setShowForm(false); setForm(BLANK); }} className="text-gray-400 hover:text-gray-600"><X size={16} /></button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-gray-600 mb-1">Certification *</label>
              <input required className={inputCls} placeholder="e.g., Solutions Architect – Associate" value={form.name} onChange={(e) => set("name", e.target.value)} />
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">Provider</label>
              <input className={inputCls} placeholder="e.g., AWS, Microsoft, CNCF" value={form.provider} onChange={(e) => set("provider", e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">Exam code</label>
              <input className={inputCls} placeholder="e.g., SAA-C03, AZ-104" value={form.exam_code} onChange={(e) => set("exam_code", e.target.value)} />
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">Exam date</label>
              <input type="date" className={inputCls} value={form.exam_date} onChange={(e) => set("exam_date", e.target.value)} />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Notes for the AI</label>
            <input className={inputCls} placeholder="e.g., strong on networking, new to serverless; prefer Python examples"
              value={form.notes} onChange={(e) => set("notes", e.target.value)} />
          </div>
          <p className="text-xs text-gray-500">Next you can upload the certification's specification or exam guide to build your study materials from it.</p>
          <div className="flex justify-end">
            <button type="submit" disabled={saving || !form.name.trim()}
              className="flex items-center gap-1.5 bg-indigo-600 text-white rounded-lg px-4 py-2 text-sm font-semibold hover:bg-indigo-700 disabled:opacity-50">
              {saving && <Loader2 size={14} className="animate-spin" />} Add certification
            </button>
          </div>
        </form>
      )}

      {error && <p className="text-sm text-red-600 mb-4">{error}</p>}

      {certs === null ? (
        !error && <p className="text-sm text-gray-400 flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Loading…</p>
      ) : certs.length === 0 && !showForm ? (
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 px-5 py-12 text-center">
          <Award size={28} className="mx-auto text-indigo-300 mb-3" />
          <p className="text-sm text-gray-600">No certifications yet</p>
          <p className="text-xs text-gray-400 mt-1">Add the certification you're preparing for to get a full study plan for its exam.</p>
        </div>
      ) : (
        <ul className="space-y-3">
          {certs.map((c) => {
            const exam = examLabel(c.exam_date);
            return (
              <li key={c.id} className="bg-white rounded-xl shadow-sm border border-gray-100 flex items-center">
                <Link to={`/study-planner/subjects/${c.id}`} className="flex-1 min-w-0 flex items-center gap-3 px-5 py-4 hover:bg-gray-50 rounded-l-xl">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-semibold text-gray-800">
                      {[c.provider, c.name].filter(Boolean).join(" ")}
                      {c.exam_code && <span className="ml-2 text-xs font-mono font-normal text-indigo-600 bg-indigo-50 rounded px-1.5 py-0.5">{c.exam_code}</span>}
                    </p>
                    <p className="text-xs mt-1 flex flex-wrap gap-x-3 gap-y-1">
                      {exam && <span className={`inline-flex items-center gap-1 ${exam.cls}`}><Calendar size={11} /> {exam.text}</span>}
                      {c.spec_filename && <span className="inline-flex items-center gap-1 text-emerald-600"><FileCheck2 size={11} /> {c.spec_filename}</span>}
                      {c.curriculum_generated_at
                        ? <span className="text-gray-400">{c.curriculum_framework || "Exam domains ready"}</span>
                        : <span className="text-amber-600">Study plan not built yet</span>}
                    </p>
                  </div>
                  <ChevronRight size={16} className="text-gray-300 flex-shrink-0" />
                </Link>
                <button onClick={() => remove(c)} disabled={deletingId === c.id} title="Delete"
                  className="px-4 py-4 text-gray-300 hover:text-rose-500 disabled:opacity-50">
                  {deletingId === c.id ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
};
