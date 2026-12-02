import type { Orchestration } from "./types";

// GET /plans/{id} carries no orchestration trace (only create and refresh do), so the
// latest trace per plan is kept for this browser tab to feed the inspection panel.
export interface SavedTrace {
  kind: "create" | "refresh";
  at: string;
  orchestration: Orchestration;
}

const KEY = "stp.traces";

function all(): Record<string, SavedTrace> {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? "{}");
  } catch {
    return {};
  }
}

export function saveTrace(planId: number, kind: SavedTrace["kind"], orchestration: Orchestration | null) {
  if (!orchestration) return;
  try {
    const t = all();
    t[planId] = { kind, at: new Date().toISOString(), orchestration };
    sessionStorage.setItem(KEY, JSON.stringify(t));
  } catch {
    /* ignore */
  }
}

export function loadTrace(planId: number): SavedTrace | null {
  return all()[planId] ?? null;
}

export function dropTrace(planId: number) {
  try {
    const t = all();
    delete t[planId];
    sessionStorage.setItem(KEY, JSON.stringify(t));
  } catch {
    /* ignore */
  }
}
