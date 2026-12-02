import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import PlanForm from "../components/PlanForm";
import { dayLabel, timestamp } from "../format";
import { saveTrace } from "../traces";
import type { PlanRequest, PlanSummary } from "../types";

export default function PlansPage() {
  const { call } = useAuth();
  const navigate = useNavigate();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const loadPlans = useCallback(() => {
    setListError(null);
    call((t) => api.listPlans(t)).then(
      (p) => setPlans([...p].sort((a, b) => b.updated_at.localeCompare(a.updated_at))),
      (e) => setListError(e.message),
    );
  }, [call]);

  useEffect(loadPlans, [loadPlans]);

  async function create(req: PlanRequest) {
    setCreating(true);
    setCreateError(null);
    try {
      const plan = await call((t) => api.createPlan(t, req));
      saveTrace(plan.id, "create", plan.orchestration);
      navigate(`/plans/${plan.id}`, { state: { plan } });
    } catch (e) {
      setCreateError(e instanceof Error ? e.message : String(e));
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="layout-two">
      <section className="card">
        <h2>Plan a new trip</h2>
        {createError && <div className="alert alert-error">{createError}</div>}
        <PlanForm busy={creating} onSubmit={create} />
      </section>

      <section className="card">
        <div className="card-head">
          <h2>My trips</h2>
          <button className="btn btn-ghost btn-sm" onClick={loadPlans}>
            Reload
          </button>
        </div>
        {listError && <div className="alert alert-error">{listError}</div>}
        {plans === null && !listError && <p className="muted">Loading…</p>}
        {plans?.length === 0 && (
          <div className="empty">
            <p>No trips yet.</p>
            <p className="muted small">Use the form to plan your first one. Try Trento for 3 days.</p>
          </div>
        )}
        {plans && plans.length > 0 && (
          <ul className="plan-list">
            {plans.map((p) => (
              <li key={p.id}>
                <Link to={`/plans/${p.id}`} className="plan-item">
                  <div>
                    <strong>{p.city}</strong>
                    <span className="muted">
                      {" "}
                      · {dayLabel(p.start_date)} · {p.days} {p.days === 1 ? "day" : "days"}
                    </span>
                  </div>
                  <div className="muted small">
                    #{p.id} · updated {timestamp(p.updated_at)}
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
