"use client";

import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  Loader2,
  ShieldAlert,
} from "lucide-react";
import type { ToolTraceItem } from "@/lib/api";

function ToolData({ label, data }: { label: string; data: Record<string, unknown> }) {
  return (
    <div>
      <p className="mb-1.5 font-semibold text-twiggy-muted">{label}</p>
      <pre
        tabIndex={0}
        aria-label={label}
        className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-twiggy-cream p-2.5 font-mono leading-5 [overflow-wrap:anywhere]"
      >
        {JSON.stringify(data, null, 2)}
      </pre>
    </div>
  );
}

export function ToolTraceCard({ trace }: { trace: ToolTraceItem }) {
  const [open, setOpen] = useState(false);
  const isRunning = trace.status === "running";
  const isBlocked = Boolean(trace.is_error);
  const errorCode =
    isBlocked && typeof trace.result?.error_code === "string" ? trace.result.error_code : null;

  return (
    <div
      className={`min-w-0 rounded-xl border text-xs text-twiggy-ink ${
        isBlocked ? "border-red-200 bg-red-50" : "border-twiggy-line bg-white"
      }`}
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex min-h-11 w-full items-center gap-2 rounded-xl px-3 py-2 text-left sm:min-h-9 [@media(hover:hover)_and_(pointer:fine)]:hover:bg-black/[.025]"
      >
        {isRunning ? (
          <Loader2 aria-hidden="true" className="h-4 w-4 shrink-0 text-twiggy-orange motion-safe:animate-spin" />
        ) : isBlocked ? (
          <ShieldAlert aria-hidden="true" className="h-4 w-4 shrink-0 text-red-700" />
        ) : (
          <CheckCircle2 aria-hidden="true" className="h-4 w-4 shrink-0 text-emerald-700" />
        )}
        <span className="sr-only">{isRunning ? "Running" : isBlocked ? "Failed" : "Completed"} MCP tool</span>
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1 font-mono [overflow-wrap:anywhere]">
          <span>{trace.name}</span>
          {errorCode && (
            <span className="font-semibold text-red-800">{errorCode}</span>
          )}
        </span>
        {typeof trace.latency_ms === "number" && !isRunning && (
          <span className="shrink-0 tabular-nums text-twiggy-muted">{trace.latency_ms} ms</span>
        )}
        <ChevronDown aria-hidden="true" className={`h-4 w-4 shrink-0 text-twiggy-muted ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div className="space-y-3 rounded-b-xl border-t border-twiggy-line bg-white p-3">
          <ToolData label="MCP Arguments" data={trace.args || {}} />
          {trace.result && <ToolData label="MCP Tool Response" data={trace.result} />}
        </div>
      )}
    </div>
  );
}
