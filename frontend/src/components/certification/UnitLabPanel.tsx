import React, { useState } from "react";
import { Check, Code2, Copy, FlaskConical, Network, Target } from "lucide-react";
import type { UnitLab } from "../../types";
import { MermaidDiagram } from "./MermaidDiagram";

const heading = "flex items-center gap-1.5 text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2";

const CodeBlock: React.FC<{ code: string; language: string }> = ({ code, language }) => {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard blocked: the code can still be selected by hand */ }
  };
  return (
    <div className="rounded-lg bg-gray-900 overflow-hidden">
      <div className="flex items-center justify-between px-3 py-1.5 bg-gray-800 text-[11px] text-gray-300">
        <span className="font-mono">{language || "code"}</span>
        <button onClick={copy} className="flex items-center gap-1 hover:text-white">
          {copied ? <><Check size={11} /> Copied</> : <><Copy size={11} /> Copy</>}
        </button>
      </div>
      <pre className="p-3 text-xs leading-relaxed text-gray-100 font-mono overflow-x-auto"><code>{code}</code></pre>
    </div>
  );
};

/** A certification domain's architecture diagram, sample implementations, hands-on labs and exam tips. */
export const UnitLabPanel: React.FC<{ lab: UnitLab }> = ({ lab }) => {
  const [done, setDone] = useState<Record<string, boolean>>({});
  const arch = lab.architecture;
  return (
    <div className="space-y-6">
      {arch && (
        <section>
          <h4 className={heading}><Network size={13} className="text-teal-600" /> Reference architecture{arch.title ? ` — ${arch.title}` : ""}</h4>
          {arch.mermaid && <MermaidDiagram source={arch.mermaid} />}
          {arch.description && <p className="text-sm text-gray-700 leading-relaxed whitespace-pre-line mt-3">{arch.description}</p>}
          {arch.components.length > 0 && (
            <div className="grid sm:grid-cols-2 gap-2 mt-3">
              {arch.components.map((c, i) => (
                <div key={i} className="rounded-lg border border-teal-100 bg-teal-50/50 px-3 py-2">
                  <p className="text-sm font-semibold text-gray-800">{c.name}</p>
                  {c.role && <p className="text-xs text-gray-600 mt-0.5 leading-relaxed">{c.role}</p>}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {lab.implementations.length > 0 && (
        <section>
          <h4 className={heading}><Code2 size={13} className="text-indigo-500" /> Sample implementations</h4>
          <div className="space-y-4">
            {lab.implementations.map((impl, i) => (
              <div key={i}>
                <p className="text-sm font-semibold text-gray-800">{impl.title}</p>
                {impl.description && <p className="text-xs text-gray-500 mb-2">{impl.description}</p>}
                <CodeBlock code={impl.code} language={impl.language} />
                {impl.walkthrough && <p className="text-sm text-gray-600 leading-relaxed whitespace-pre-line mt-2">{impl.walkthrough}</p>}
              </div>
            ))}
          </div>
        </section>
      )}

      {lab.labs.length > 0 && (
        <section>
          <h4 className={heading}><FlaskConical size={13} className="text-emerald-600" /> Hands-on labs</h4>
          <div className="space-y-3">
            {lab.labs.map((l, li) => (
              <div key={li} className="rounded-xl border border-emerald-100 bg-emerald-50/30 p-3.5">
                <p className="text-sm font-semibold text-gray-800">Lab {li + 1}: {l.title}</p>
                {l.goal && <p className="text-xs text-gray-500 mt-0.5">{l.goal}</p>}
                <ol className="mt-2 space-y-1.5">
                  {l.steps.map((step, si) => {
                    const key = `${li}-${si}`;
                    return (
                      <li key={si}>
                        <label className="flex items-start gap-2 text-sm text-gray-700 cursor-pointer">
                          <input type="checkbox" className="mt-1" checked={!!done[key]}
                            onChange={() => setDone((d) => ({ ...d, [key]: !d[key] }))} />
                          <span className={`whitespace-pre-line ${done[key] ? "line-through text-gray-400" : ""}`}>
                            <span className="text-gray-400 mr-1">{si + 1}.</span>{step}
                          </span>
                        </label>
                      </li>
                    );
                  })}
                </ol>
                {l.verify && (
                  <p className="text-xs text-emerald-800 bg-white border border-emerald-100 rounded-md px-2.5 py-1.5 mt-2">
                    <b>Check:</b> {l.verify}
                  </p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {lab.exam_tips.length > 0 && (
        <section>
          <h4 className={heading}><Target size={13} className="text-rose-500" /> Exam tips</h4>
          <ul className="space-y-1.5">
            {lab.exam_tips.map((t, i) => (
              <li key={i} className="flex gap-2 text-sm text-gray-700"><span className="text-rose-400">•</span>{t}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
};
