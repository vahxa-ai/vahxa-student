import React, { useState } from "react";
import { Download, FileCode2, FolderDown, Loader2, RefreshCw } from "lucide-react";
import { curriculumApi, apiErrorMessage } from "../../services/api";
import type { CurriculumUnit } from "../../types";

const formatSize = (bytes: number) => (bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`);

/** Errors from a blob request arrive as a Blob; read the JSON "detail" out of it. */
async function downloadError(err: unknown): Promise<string> {
  const data = (err as { response?: { data?: unknown } })?.response?.data;
  if (data instanceof Blob) {
    try {
      const detail = JSON.parse(await data.text())?.detail;
      if (typeof detail === "string") return detail;
    } catch { /* not JSON: fall through */ }
  }
  return apiErrorMessage(err);
}

/** Package a certification domain's sample code as a runnable project zip (README, run scripts, docs). */
export const ProjectDownload: React.FC<{
  subjectId: number;
  unit: CurriculumUnit;
  onUnit: (u: CurriculumUnit) => void;
}> = ({ subjectId, unit, onUnit }) => {
  const [building, setBuilding] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showFiles, setShowFiles] = useState(false);
  const project = unit.project;

  const download = async (name: string) => {
    setDownloading(true);
    try { await curriculumApi.downloadUnitProject(subjectId, unit.id, name); }
    catch (err) { setError(await downloadError(err)); }
    finally { setDownloading(false); }
  };

  const [reconnecting, setReconnecting] = useState(false);

  const build = async (force = false) => {
    setBuilding(true); setError(null); setReconnecting(false);
    try {
      // A dropped connection does not stop the build on the server: asking again re-attaches to it
      // (or returns the finished project), so retry a few times before giving up.
      for (let attempt = 0; ; attempt++) {
        try {
          const updated = await curriculumApi.generateUnitProject(subjectId, unit.id, force && attempt === 0);
          onUnit(updated);
          if (updated.project) await download(updated.project.name);
          return;
        } catch (err) {
          const networkError = !(err as { response?: unknown })?.response;
          if (!networkError || attempt >= 3) throw err;
          setReconnecting(true);
          await new Promise((r) => setTimeout(r, 5000));
        }
      }
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setBuilding(false); setReconnecting(false);
    }
  };

  return (
    <section className="mb-6 rounded-xl border border-indigo-100 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h4 className="flex items-center gap-1.5 text-xs font-semibold text-gray-600 uppercase tracking-wide">
            <FolderDown size={13} className="text-indigo-500" /> Run it locally, on AWS or Google Cloud
          </h4>
          {project ? (
            <>
              <p className="text-sm font-semibold text-gray-800 mt-1">{project.title}</p>
              {project.summary && <p className="text-xs text-gray-500 mt-0.5 leading-relaxed">{project.summary}</p>}
            </>
          ) : (
            <p className="text-xs text-gray-500 mt-1 leading-relaxed">
              Get the sample code as a ready-to-run project: unzip it into a folder and follow README.md. Run it
              locally for free, then deploy the same project to AWS or Google Cloud by changing one setting. The
              README covers prerequisites, sign-in, configuration, copy-paste commands for Windows and
              macOS/Linux, verifying, experimenting, clean-up and troubleshooting for each.
            </p>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {project ? (
            <>
              <button onClick={() => download(project.name)} disabled={downloading || building}
                className="inline-flex items-center gap-1.5 bg-indigo-600 text-white rounded-lg px-3.5 py-2 text-sm font-semibold hover:bg-indigo-700 disabled:opacity-50">
                {downloading ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />} Download .zip
              </button>
              <button onClick={() => build(true)} disabled={building || downloading} title="Rebuild the project"
                className="flex items-center gap-1 text-xs text-gray-400 hover:text-indigo-700 disabled:opacity-40">
                <RefreshCw size={11} /> Rebuild
              </button>
            </>
          ) : (
            <button onClick={() => build()} disabled={building}
              className="inline-flex items-center gap-1.5 bg-indigo-600 text-white rounded-lg px-3.5 py-2 text-sm font-semibold hover:bg-indigo-700 disabled:opacity-50">
              {building ? <Loader2 size={14} className="animate-spin" /> : <FolderDown size={14} />} Download as project
            </button>
          )}
        </div>
      </div>

      {building && (
        <p className="flex items-center gap-2 text-xs text-gray-500 mt-3">
          <Loader2 size={12} className="animate-spin text-indigo-500" />
          {reconnecting
            ? "The connection dropped — reconnecting to the build, which is still running on the server…"
            : "Building the project for local, AWS and Google Cloud, then reviewing it so it runs as written. This takes 4–8 minutes — you can keep studying in another tab…"}
        </p>
      )}
      {error && <p className="text-xs text-red-600 mt-3">{error}</p>}

      {project && (
        <div className="mt-3">
          <button onClick={() => setShowFiles((v) => !v)} className="text-xs font-medium text-indigo-600 hover:underline">
            {showFiles ? "Hide" : "Show"} {project.files.length} files
          </button>
          {showFiles && (
            <ul className="mt-2 rounded-lg border border-gray-100 divide-y divide-gray-50 text-xs font-mono">
              {project.files.map((f) => (
                <li key={f.path} className="flex items-center justify-between gap-3 px-3 py-1.5">
                  <span className="flex items-center gap-1.5 min-w-0 text-gray-700">
                    <FileCode2 size={12} className="shrink-0 text-gray-400" />
                    <span className="truncate">{project.name}/{f.path}</span>
                  </span>
                  <span className="text-gray-400 shrink-0">{formatSize(f.size)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
};
