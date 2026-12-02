import { WEATHER, dayLabel, minutes } from "../format";
import type { DayChange, DayPlan } from "../types";

const SETTING_ICON = { indoor: "🏛", outdoor: "🌳", mixed: "⛅" } as const;

export default function DayCard({ day, index, change }: { day: DayPlan; index: number; change?: DayChange }) {
  const w = WEATHER[day.label] ?? WEATHER.unknown;
  const added = new Set(change?.added ?? []);
  const delta = change ? change.new_score - change.old_score : 0;

  return (
    <article className={`card day day-${day.label} ${change ? "day-changed" : ""}`}>
      <header className="day-head">
        <div>
          <div className="day-index">Day {index + 1}</div>
          <h3>{dayLabel(day.date)}</h3>
        </div>
        <div className="weather">
          <span className="weather-icon" aria-hidden>
            {w.icon}
          </span>
          <div>
            <span className={`badge badge-${day.label}`}>{w.text}</span>
            <div className="muted small">{day.summary ?? "no forecast"}</div>
          </div>
        </div>
      </header>

      <div className="score" title="Outdoor suitability score (0–100)">
        <div className="score-bar">
          <span style={{ width: `${Math.max(0, Math.min(100, day.outdoor_score))}%` }} />
        </div>
        <span className="score-num">{day.outdoor_score}</span>
      </div>

      {change && (
        <div className="change-box">
          <strong>Changed after refresh:</strong>{" "}
          {change.old_score !== change.new_score && (
            <span>
              score {change.old_score} → {change.new_score}{" "}
              <span className={delta > 0 ? "up" : "down"}>
                ({delta > 0 ? "+" : ""}
                {delta})
              </span>
            </span>
          )}
          {change.old_label !== change.new_label && (
            <span>
              {" "}
              · {WEATHER[change.old_label]?.text} → {WEATHER[change.new_label]?.text}
            </span>
          )}
          {change.removed.length > 0 && (
            <div className="removed">
              Removed:{" "}
              {change.removed.map((n) => (
                <s key={n}>{n}</s>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="day-stats">
        <span>🚶 {day.walking_km.toFixed(1)} km</span>
        <span>⏱ {minutes(day.total_minutes)}</span>
        <span>
          📍 {day.stops.length} {day.stops.length === 1 ? "stop" : "stops"}
        </span>
      </div>

      {day.stops.length === 0 ? (
        <p className="muted small">No stops planned for this day.</p>
      ) : (
        <ol className="stops">
          {[...day.stops]
            .sort((a, b) => a.order - b.order)
            .map((s) => (
              <li key={`${s.order}-${s.poi.id}`} className={added.has(s.poi.name) ? "stop-added" : ""}>
                <span className="stop-num">{s.order}</span>
                <div className="stop-body">
                  <div className="stop-name">
                    {s.poi.name}
                    {s.poi.notable && (
                      <span className="star" title="Notable (has a Wikipedia/Wikidata entry)">
                        ★
                      </span>
                    )}
                    {added.has(s.poi.name) && <span className="badge badge-new">new</span>}
                  </div>
                  <div className="stop-meta">
                    <span className="cat">{s.poi.category}</span>
                    <span className={`setting setting-${s.setting}`}>
                      {SETTING_ICON[s.setting]} {s.setting}
                    </span>
                    <span>{s.visit_minutes} min</span>
                    <span>+{s.leg_km.toFixed(1)} km</span>
                  </div>
                </div>
              </li>
            ))}
        </ol>
      )}

      {day.notes.length > 0 && (
        <ul className="notes">
          {day.notes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      )}
    </article>
  );
}
