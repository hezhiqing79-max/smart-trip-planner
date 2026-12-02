import { useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api";
import { useAuth } from "./auth";
import LoginPage from "./pages/LoginPage";
import PlanDetailPage from "./pages/PlanDetailPage";
import PlansPage from "./pages/PlansPage";
import type { Health } from "./types";

function RequireAuth({ children }: { children: ReactNode }) {
  const { session } = useAuth();
  const location = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <>{children}</>;
}

function ApiStatus() {
  const [health, setHealth] = useState<Health | null | "down">(null);
  useEffect(() => {
    let alive = true;
    const check = () =>
      api.health().then(
        (h) => alive && setHealth(h),
        () => alive && setHealth("down"),
      );
    check();
    const id = window.setInterval(check, 30_000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  if (health === null) return null;
  const state = health === "down" ? "down" : health.status;
  const down =
    health === "down" ? [] : Object.entries(health.dependencies).filter(([, v]) => v === "down").map(([k]) => k);
  const title =
    state === "down"
      ? "API unreachable on port 8000"
      : state === "ok"
        ? "All 6 services are up"
        : `Down: ${down.join(", ")}`;
  return (
    <span className={`status status-${state}`} title={title}>
      <span className="dot" aria-hidden />
      <span className="status-label">{state === "ok" ? "API online" : state === "down" ? "API offline" : "Degraded"}</span>
    </span>
  );
}

function Header() {
  const { session, logout } = useAuth();
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden>
            ➤
          </span>
          Smart Trip Planner
        </Link>
        <div className="topbar-right">
          <ApiStatus />
          {session && (
            <>
              <span className="user" title="Logged in">
                {session.username}
              </span>
              <button className="btn btn-ghost btn-sm" onClick={() => logout()}>
                Log out
              </button>
            </>
          )}
        </div>
      </div>
    </header>
  );
}

export default function App() {
  return (
    <>
      <Header />
      <main className="container">
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <RequireAuth>
                <PlansPage />
              </RequireAuth>
            }
          />
          <Route
            path="/plans/:id"
            element={
              <RequireAuth>
                <PlanDetailPage />
              </RequireAuth>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}
