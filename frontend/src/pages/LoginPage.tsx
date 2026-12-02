import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../api";
import { useAuth } from "../auth";

type Mode = "login" | "register";

// Same rules as logic-auth, checked here for faster feedback.
const USERNAME_RE = /^[a-zA-Z0-9_.-]{3,32}$/;

export default function LoginPage() {
  const { session, notice, login, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  const [mode, setMode] = useState<Mode>("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (session) return <Navigate to={from} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (mode === "register") {
      if (!USERNAME_RE.test(username))
        return setError("Username: 3–32 characters, letters, digits, '.', '_' or '-'.");
      if (password.length < 6) return setError("Password must be at least 6 characters.");
    }
    setBusy(true);
    try {
      await (mode === "login" ? login(username.trim(), password) : register(username.trim(), password));
      navigate(from, { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setError("Wrong username or password.");
      else if (err instanceof ApiError && err.status === 409) setError("That username is already taken.");
      else setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <section className="card auth-card">
        <h1>{mode === "login" ? "Welcome back" : "Create an account"}</h1>
        <p className="muted">Weather-aware city itineraries, planned from live forecasts and OpenStreetMap.</p>

        <div className="tabs" role="tablist">
          {(["login", "register"] as Mode[]).map((m) => (
            <button
              key={m}
              role="tab"
              aria-selected={mode === m}
              className={`tab ${mode === m ? "active" : ""}`}
              onClick={() => {
                setMode(m);
                setError(null);
              }}
              type="button"
            >
              {m === "login" ? "Log in" : "Register"}
            </button>
          ))}
        </div>

        {notice && !error && <div className="alert alert-info">{notice}</div>}
        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={submit} className="form">
          <label className="field">
            <span>Username</span>
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              autoCapitalize="none"
              required
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              required
            />
            {mode === "register" && <small className="muted">At least 6 characters.</small>}
          </label>
          <button className="btn btn-primary btn-block" disabled={busy}>
            {busy ? "Please wait…" : mode === "login" ? "Log in" : "Register and log in"}
          </button>
        </form>
      </section>
    </div>
  );
}
