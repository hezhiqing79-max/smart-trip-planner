import { useEffect, useState, type FormEvent } from "react";
import { addDays, isoDate } from "../format";
import { INTERESTS, type Interest, type PlanRequest } from "../types";

interface Props {
  busy: boolean;
  onSubmit: (req: PlanRequest) => void;
}

// The forecast covers 16 days: the trip must start within 15 days from today.
const MAX_AHEAD = 15;

export default function PlanForm({ busy, onSubmit }: Props) {
  const today = isoDate(new Date());
  const [city, setCity] = useState("Trento");
  const [startDate, setStartDate] = useState(today);
  const [days, setDays] = useState(3);
  const [interests, setInterests] = useState<Interest[]>(["culture", "nature"]);
  const [maxStops, setMaxStops] = useState(4);
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!busy) return setElapsed(0);
    const t0 = Date.now();
    const id = window.setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 500);
    return () => window.clearInterval(id);
  }, [busy]);

  function toggle(i: Interest) {
    setInterests((cur) => (cur.includes(i) ? cur.filter((x) => x !== i) : [...cur, i]));
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    onSubmit({ city: city.trim(), start_date: startDate, days, interests, max_stops_per_day: maxStops });
  }

  return (
    <form className="form" onSubmit={submit}>
      <label className="field">
        <span>City</span>
        <input value={city} onChange={(e) => setCity(e.target.value)} minLength={2} maxLength={100} required />
      </label>

      <div className="row">
        <label className="field">
          <span>Start date</span>
          <input
            type="date"
            value={startDate}
            min={today}
            max={isoDate(addDays(new Date(), MAX_AHEAD))}
            onChange={(e) => setStartDate(e.target.value)}
            required
          />
        </label>
        <label className="field field-narrow">
          <span>Days</span>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[1, 2, 3, 4, 5, 6, 7].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
      </div>

      <fieldset className="field">
        <legend>Interests</legend>
        <div className="chips">
          {INTERESTS.map((i) => (
            <label key={i} className={`chip ${interests.includes(i) ? "on" : ""}`}>
              <input type="checkbox" checked={interests.includes(i)} onChange={() => toggle(i)} />
              {i}
            </label>
          ))}
        </div>
        <small className="muted">None selected means all kinds of places.</small>
      </fieldset>

      <label className="field">
        <span>Stops per day: {maxStops}</span>
        <input type="range" min={1} max={8} value={maxStops} onChange={(e) => setMaxStops(Number(e.target.value))} />
      </label>

      <button className="btn btn-primary btn-block" disabled={busy}>
        {busy ? `Planning… ${elapsed}s` : "Plan my trip"}
      </button>
      {busy && (
        <p className="muted small">
          Geocoding the city, then fetching the forecast and places in parallel. Map servers can be slow; after 20 s a
          bundled snapshot is used.
        </p>
      )}
    </form>
  );
}
