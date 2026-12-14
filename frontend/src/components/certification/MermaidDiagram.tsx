import React, { useEffect, useId, useState } from "react";
import { AlertTriangle, Loader2 } from "lucide-react";

/** The slice of mermaid's API used here. (Its bundled type definitions need TypeScript 5, so they're not imported.) */
interface MermaidApi {
  initialize: (config: Record<string, unknown>) => void;
  render: (id: string, source: string) => Promise<{ svg: string }>;
}

let mermaidReady: Promise<MermaidApi> | null = null;

/** Mermaid is large, so it's loaded only when a diagram is first shown. */
const loadMermaid = () => {
  if (!mermaidReady) {
    // `as string` keeps TypeScript from resolving the package's types; webpack still bundles it as a lazy chunk.
    mermaidReady = import(/* webpackChunkName: "mermaid" */ "mermaid" as string).then(({ default: mermaid }: { default: MermaidApi }) => {
      mermaid.initialize({
        startOnLoad: false,
        securityLevel: "strict",        // AI-written source: no HTML labels, scripts or click handlers
        theme: "neutral",
        flowchart: { htmlLabels: false, curve: "basis" },
      });
      return mermaid;
    });
  }
  return mermaidReady;
};

/** Renders Mermaid source as an SVG; shows the source instead if it doesn't parse. */
export const MermaidDiagram: React.FC<{ source: string }> = ({ source }) => {
  const id = "mmd-" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const [svg, setSvg] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setSvg(null);
    setFailed(false);
    loadMermaid()
      .then((mermaid) => mermaid.render(id, source))
      .then(({ svg }) => { if (!cancelled) setSvg(svg); })
      .catch(() => {
        document.getElementById("d" + id)?.remove();   // mermaid leaves its error graphic in <body>
        if (!cancelled) setFailed(true);
      });
    return () => { cancelled = true; };
  }, [id, source]);

  if (failed) {
    return (
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
        <p className="flex items-center gap-1.5 text-xs text-amber-800 mb-2">
          <AlertTriangle size={13} /> The diagram couldn't be drawn. Here is its outline. Use “Regenerate” to try again.
        </p>
        <pre className="text-xs text-gray-700 whitespace-pre-wrap font-mono">{source}</pre>
      </div>
    );
  }
  if (!svg) {
    return <p className="flex items-center gap-2 text-xs text-gray-400 py-6 justify-center"><Loader2 size={13} className="animate-spin" /> Drawing diagram…</p>;
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-gray-100 bg-white p-3 [&_svg]:mx-auto [&_svg]:max-w-full [&_svg]:h-auto"
      // The SVG comes from mermaid with securityLevel "strict", which sanitizes labels
      dangerouslySetInnerHTML={{ __html: svg }} />
  );
};
