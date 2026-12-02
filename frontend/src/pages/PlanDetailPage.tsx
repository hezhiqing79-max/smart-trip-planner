import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import DayCard from "../components/DayCard";
import InspectPanel from "../components/InspectPanel";
import { longDate, timestamp } from "../format";
import { dropTrace, loadTrace, saveTrace, type SavedTrace } from "../traces";
import type { Plan, RefreshResult } from "../types";

export default function PlanDetailPage() {
  const { id } = useParams();
  const planId = Number(id);
  const { call } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  // A freshly created plan is passed in router state, saving one round trip.
  const passed = (location.state as { plan?: Plan } | null)?.plan;

  const [plan, setPlan] = useState<Plan | null>(passed?.id === planId ? passed : null);
  const [error, setError] = useState<{ status: number; message: string } | null>(null);
  const [trace, setTrace] = useState<SavedTrace | null>(() => loadTrace(planId));
  const [refresh, setRefresh] = useState<RefreshResult | null>(null);
  const [busy, setBusy] = useState<"refresh" | "delete" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    if (!Number.isInteger(planId) || planId < 1) {
      setError({ status: 404, message: "Invalid plan id" });
      return;
    }
    setTrace(loadTrace(planId));
    setRefresh(null);
    setError(null);
    // Router state survives a browser reload, so it is only a first paint: always fetch.
    setPlan((cur) => (cur?.id === planId ? cur : null));
    let alive = true;
    call((t) => api.getPlan(t, planId)).then(
      (p) => alive && setPlan(p),
      (e) => alive && setError({ status: e instanceof ApiError ? e.status : 0, message: e.message }),
    );
    return () => {
      alive = false;
    };
  }, [planId, call]);

  async function doRefresh() {
    setBusy("refresh");
    setActionError(null);
    try {
      const r = await call((t) => api.refreshPlan(t, planId));
      setPlan(r.plan);
      setRefresh(r);
      saveTrace(planId, "refresh", r.plan.orchestration);
      setTrace(loadTrace(planId));
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function doDelete() {
    setBusy("delete");
    setActionError(null);
    try {
      await call((t) => api.deletePlan(t, planId));
      dropTrace(planId);
      navigate("/", { replace: true });
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
      setBusy(null);
      setConfirmDelete(false);
    }
  }

  if (error) {
    return (
      <div className="card">
        <Link to="/" className="back">
          ← All trips
        </Link>
        <h2>{error.status === 404 ? "Trip not found" : error.status === 403 ? "Not your trip" : "Could not load trip"}</h2>
        <p className="muted">{error.message}</p>
      </div>
    );
  }
  if (!plan) return <p className="muted">Loading trip…</p>;

  const changes = new Map((refresh?.changes ?? []).map((c) => [c.date, c]));
  const end = plan.days.length ? plan.days[plan.days.length - 1].date : plan.start_date;

  return (
    <div className="detail">
      <Link to="/" className="back">
        ← All trips
      </Link>

      <section className="card plan-head">
        <div>
          <h1>{plan.city.name}</h1>
          <p className="muted">{plan.city.display_name}</p>
          <p className="small">
            {longDate(plan.start_date)} – {longDate(end)} · {plan.days.length}{" "}
            {plan.days.length === 1 ? "day" : "days"} · plan #{plan.id} · updated {timestamp(plan.updated_at)}
          </p>
        </div>
        <div className="actions">
          <button className="btn btn-primary" onClick={doRefresh} disabled={busy !== null}>
            {busy === "refresh" ? "Refreshing…" : "↻ Refresh forecast"}
          </button>
          {!confirmDelete ? (
            <button className="btn btn-danger-ghost" onClick={() => setConfirmDelete(true)} disabled={busy !== null}>
              Delete
            </button>
          ) : (
            <span className="confirm">
              <span className="small">Delete this trip?</span>
              <button className="btn btn-danger btn-sm" onClick={doDelete} disabled={busy !== null}>
                {busy === "delete" ? "Deleting…" : "Yes, delete"}
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => setConfirmDelete(false)}>
                Cancel
              </button>
            </span>
          )}
        </div>
      </section>

      {actionError && <div className="alert alert-error">{actionError}</div>}

      {refresh && (
        <div className={`alert ${refresh.changed ? "alert-change" : "alert-ok"}`} role="status">
          {refresh.changed
            ? `Forecast changed: ${refresh.changes.length} ${refresh.changes.length === 1 ? "day was" : "days were"} re-planned. Changes are highlighted below.`
            : "Forecast checked: no changes, the plan is still optimal."}
        </div>
      )}

      {plan.warnings.length > 0 && (
        <div className="alert alert-warn">
          {plan.warnings.map((w, i) => (
            <div key={i}>⚠ {w}</div>
          ))}
        </div>
      )}

      <div className="days">
        {plan.days.map((d, i) => (
          <DayCard key={d.date} day={d} index={i} change={changes.get(d.date)} />
        ))}
      </div>

      <InspectPanel plan={plan} trace={trace} />
    </div>
  );
}
