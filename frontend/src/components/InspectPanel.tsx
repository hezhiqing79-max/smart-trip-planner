import { timestamp } from "../format";
import type { SavedTrace } from "../traces";
import type { Plan } from "../types";

function statusClass(s: number | null) {
  if (s === null) return "st-err";
  return s < 300 ? "st-ok" : s < 500 ? "st-warn" : "st-err";
}

export default function InspectPanel({ plan, trace }: { plan: Plan; trace: SavedTrace | null }) {
  const o = trace?.orchestration;
  const max = o ? Math.max(1, ...o.steps.map((s) => s.ms)) : 1;

  return (
    <details className="card inspect">
      <summary>
        <span>Inspect: orchestration and data sources</span>
        {o && <span className="muted small">last {trace!.kind}: {o.total_ms} ms</span>}
      </summary>

      <h4>Data sources</h4>
      <table className="kv">
        <tbody>
          {Object.entries(plan.sources).map(([k, v]) => (
            <tr key={k}>
              <th>{k}</th>
              <td>
                <code>{v}</code>
              </td>
            </tr>
          ))}
          <tr>
            <th>location</th>
            <td>
              <code>
                {plan.city.lat.toFixed(4)}, {plan.city.lon.toFixed(4)}
              </code>{" "}
              <span className="muted small">{plan.city.display_name}</span>
            </td>
          </tr>
          <tr>
            <th>created / updated</th>
            <td className="small">
              {timestamp(plan.created_at)} / {timestamp(plan.updated_at)}
            </td>
          </tr>
        </tbody>
      </table>

      <h4>Service calls</h4>
      {!o ? (
        <p className="muted small">
          The service-call trace is returned only when a plan is created or refreshed. Click <b>Refresh forecast</b>{" "}
          to see one.
        </p>
      ) : (
        <>
          <p className="muted small">
            Last {trace!.kind} at {timestamp(trace!.at)}, total {o.total_ms} ms. Steps with the same number (2a, 2b)
            ran in parallel.
          </p>
          <div className="table-scroll">
            <table className="trace">
              <thead>
                <tr>
                  <th>Step</th>
                  <th>Service</th>
                  <th>Call</th>
                  <th>Status</th>
                  <th className="num">ms</th>
                  <th className="bar-col" aria-hidden />
                </tr>
              </thead>
              <tbody>
                {o.steps.map((s, i) => (
                  <tr key={i}>
                    <td>{s.step}</td>
                    <td>
                      <code>{s.service}</code>
                    </td>
                    <td>
                      <code>{s.call}</code>
                    </td>
                    <td>
                      <span className={`st ${statusClass(s.status)}`}>{s.status ?? "failed"}</span>
                    </td>
                    <td className="num">{s.ms}</td>
                    <td className="bar-col">
                      <div className="tbar">
                        <span style={{ width: `${(s.ms / max) * 100}%` }} />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </details>
  );
}
