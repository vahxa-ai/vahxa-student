import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { format } from "date-fns";
import { FileUp, Info, Loader2, Timer, Trash2, Upload } from "lucide-react";
import { questionSetApi, apiErrorMessage } from "../../services/api";
import type { QuestionSetList } from "../../types";

/** Upload past papers / worksheets and practise them like sample tests (answers revealed after submitting). */
export const QuestionPapersCard: React.FC<{ subjectId: number }> = ({ subjectId }) => {
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const [list, setList] = useState<QuestionSetList | null>(null);
  const [busy, setBusy] = useState<{ what: "upload" | "start" | "delete"; id?: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    questionSetApi.list(subjectId).then(setList).catch((err) => setError(apiErrorMessage(err)));
  }, [subjectId]);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setBusy({ what: "upload" }); setError(null);
    try { setList(await questionSetApi.upload(subjectId, file)); }
    catch (err) { setError(apiErrorMessage(err)); }
    finally { setBusy(null); if (inputRef.current) inputRef.current.value = ""; }
  };

  const start = async (id: number, timed: boolean) => {
    setBusy({ what: "start", id }); setError(null);
    try {
      const attempt = await questionSetApi.start(id, timed);
      navigate(`/study-planner/subjects/${subjectId}/sample-tests/${attempt.id}`);
    } catch (err) {
      setError(apiErrorMessage(err)); setBusy(null);
    }
  };

  const remove = async (id: number, title: string) => {
    if (!window.confirm(`Delete "${title}"? Your past results for it are kept.`)) return;
    setBusy({ what: "delete", id }); setError(null);
    try {
      await questionSetApi.remove(id);
      setList((l) => l && { ...l, sets: l.sets.filter((s) => s.id !== id) });
    } catch (err) { setError(apiErrorMessage(err)); }
    finally { setBusy(null); }
  };

  const atLimit = !!list && list.sets.length >= list.limit;

  return (
    <div className="bg-white rounded-xl shadow-sm border border-gray-100 mt-5">
      <div className="px-5 py-4 border-b border-gray-100 flex items-start justify-between gap-3 flex-wrap">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-gray-700 flex items-center gap-1.5">
            <FileUp size={15} className="text-sky-600" /> Your question papers
          </h2>
          <p className="text-xs text-gray-500 mt-0.5 max-w-xl">
            Upload a past paper, worksheet or question bank (PDF, Word, .txt or .md, up to 15 MB) and practise it here.
            The answer key or mark scheme in the document is used when there is one; otherwise answers are worked out and checked.
          </p>
        </div>
        <input ref={inputRef} type="file" className="hidden" accept=".pdf,.docx,.txt,.md,.markdown"
          onChange={(e) => upload(e.target.files?.[0])} />
        <button onClick={() => inputRef.current?.click()} disabled={busy !== null || atLimit}
          title={atLimit ? `You can keep up to ${list?.limit} papers per subject` : undefined}
          className="flex items-center gap-1.5 text-xs font-medium border border-sky-300 text-sky-700 rounded-lg px-3 py-1.5 hover:bg-sky-50 disabled:opacity-50">
          {busy?.what === "upload" ? <Loader2 size={12} className="animate-spin" /> : <Upload size={12} />}
          {busy?.what === "upload" ? "Reading…" : "Upload a paper"}
        </button>
      </div>

      <div className="p-4 sm:px-5 space-y-2">
        {busy?.what === "upload" && (
          <p className="text-xs text-gray-500 flex items-center gap-1.5">
            <Loader2 size={12} className="animate-spin text-sky-600" /> Reading the questions and checking the answers — this can take a few minutes…
          </p>
        )}
        {!list && !error && <p className="text-xs text-gray-400 flex items-center gap-1.5"><Loader2 size={12} className="animate-spin" /> Loading…</p>}
        {list && list.sets.length === 0 && busy?.what !== "upload" && (
          <p className="text-xs text-gray-500">No papers yet.</p>
        )}
        {list?.sets.map((s) => {
          const questions = s.sections.reduce((n, sec) => n + sec.questions, 0);
          const rowBusy = busy !== null;
          return (
            <div key={s.id} className="rounded-lg border border-gray-100 px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <div className="flex-1 min-w-[10rem]">
                  <p className="text-sm font-semibold text-gray-800">{s.title}</p>
                  <p className="text-xs text-gray-500">
                    {questions} question{questions !== 1 ? "s" : ""} · {s.total_marks} marks · {s.duration_minutes} min
                    {s.best_percent !== null && <> · best <b className={s.best_percent >= 75 ? "text-emerald-600" : s.best_percent >= 50 ? "text-amber-600" : "text-rose-600"}>{s.best_percent}%</b></>}
                  </p>
                  <p className="text-[11px] text-gray-400 truncate">{s.filename} · added {format(new Date(s.created_at + "Z"), "MMM d")}</p>
                </div>
                {s.in_progress_attempt_id ? (
                  <Link to={`/study-planner/subjects/${subjectId}/sample-tests/${s.in_progress_attempt_id}`}
                    className="text-xs font-semibold bg-sky-600 text-white rounded-lg px-3 py-2 hover:bg-sky-700">Resume</Link>
                ) : (
                  <div className="flex gap-1.5">
                    <button onClick={() => start(s.id, false)} disabled={rowBusy}
                      className="text-xs font-semibold bg-sky-600 text-white rounded-lg px-3 py-2 hover:bg-sky-700 disabled:opacity-50">
                      {busy?.what === "start" && busy.id === s.id ? <Loader2 size={12} className="animate-spin" /> : s.attempts ? "Retake" : "Start"}
                    </button>
                    <button onClick={() => start(s.id, true)} disabled={rowBusy}
                      className="inline-flex items-center gap-1 text-xs font-medium border border-sky-200 text-sky-700 rounded-lg px-2.5 py-2 hover:bg-sky-50 disabled:opacity-50">
                      <Timer size={12} /> Timed
                    </button>
                  </div>
                )}
                <button onClick={() => remove(s.id, s.title)} disabled={rowBusy} title="Delete paper" aria-label={`Delete ${s.title}`}
                  className="p-1.5 text-gray-400 hover:text-rose-500 disabled:opacity-50">
                  {busy?.what === "delete" && busy.id === s.id ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
                </button>
              </div>
              {s.notes.length > 0 && (
                <ul className="mt-2 space-y-0.5">
                  {s.notes.map((n, i) => (
                    <li key={i} className="text-[11px] text-amber-700 flex items-start gap-1"><Info size={11} className="mt-0.5 flex-shrink-0" /> {n}</li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
        {error && <p className="text-sm text-red-600">{error}</p>}
        <p className="text-[11px] text-gray-400 pt-1">Papers you upload are private to you. Only the questions are kept, not the file.</p>
      </div>
    </div>
  );
};
