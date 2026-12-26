"use client";

import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import type { ToolTraceItem } from "@/lib/api";

export function ToolTraceCard({ trace }: { trace: ToolTraceItem }) {
  const [open, setOpen] = useState(false);
  const isRunning = trace.status === "running";
  const isBlocked = Boolean(trace.is_error);
  const errorCode =
    isBlocked && typeof trace.result?.error_code === "string" ? trace.result.error_code : null;

  return (
    <div
      className={`rounded-xl border text-xs transition-colors ${
        isBlocked
          ? "border-rose-500/40 bg-rose-950/25"
          : isRunning
          ? "border-amber-500/40 bg-amber-950/20"
          : "border-[#262B36] bg-[#13161D]"
      }`}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left"
      >
        <div className="flex items-center gap-2 min-w-0">
          {isRunning ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-400 shrink-0" />
          ) : isBlocked ? (
            <ShieldAlert className="h-3.5 w-3.5 text-rose-400 shrink-0" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
          )}

          <span className="inline-flex items-center gap-1 font-mono font-medium text-slate-200 truncate">
            <Wrench className="h-3 w-3 text-[#FC8019]" />
            {trace.name}
          </span>

          {errorCode && (
            <span className="rounded-md bg-rose-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-rose-300 shrink-0">
              {errorCode}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 text-slate-400 shrink-0">
          {typeof trace.latency_ms === "number" && !isRunning && (
            <span className="font-mono text-[10px]">{trace.latency_ms}ms</span>
          )}
          {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        </div>
      </button>

      {open && (
        <div className="border-t border-[#262B36] px-3 py-2 space-y-2 font-mono text-[11px]">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1">
              MCP Arguments
            </div>
            <pre className="overflow-x-auto rounded-lg bg-black/40 p-2 text-slate-300">
              {JSON.stringify(trace.args || {}, null, 2)}
            </pre>
          </div>
          {trace.result && (
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1">
                MCP Tool Response
              </div>
              <pre className="max-h-48 overflow-auto rounded-lg bg-black/40 p-2 text-slate-300">
                {JSON.stringify(trace.result, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
