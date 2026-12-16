import { useId, useMemo, useState } from "react";
import type { Hero } from "../data";
import { fmt } from "../data";
import { go } from "../router";

export function HeroSearch({ heroes, autoFocus }: { heroes: Hero[]; autoFocus?: boolean }) {
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();
  const matches = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return [];
    return heroes
      .filter((h) => h.name.toLowerCase().includes(needle))
      .sort((a, b) => Number(!a.name.toLowerCase().startsWith(needle)) - Number(!b.name.toLowerCase().startsWith(needle)) || b.buys - a.buys)
      .slice(0, 7);
  }, [q, heroes]);

  return (
    <div className="search">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" />
      </svg>
      <input
        type="search"
        placeholder="Search a hero, like Sniper"
        aria-label="Search a hero"
        role="combobox"
        aria-expanded={matches.length > 0}
        aria-controls={listId}
        autoFocus={autoFocus}
        value={q}
        onChange={(e) => { setQ(e.target.value); setActive(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, matches.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          if (e.key === "Enter" && matches[active]) go(`/hero/${matches[active].slug}`);
          if (e.key === "Escape") setQ("");
        }}
      />
      {matches.length > 0 && (
        <ul className="suggest" id={listId} role="listbox">
          {matches.map((h, i) => (
            <li key={h.id}>
              <a href={`#/hero/${h.slug}`} role="option" aria-selected={i === active}>
                <img src={h.img} alt="" width={48} height={27} />
                <span>{h.name}</span>
                <span className="count num">{fmt(h.buys)} buys</span>
              </a>
            </li>
          ))}
        </ul>
      )}
      {q.trim() && matches.length === 0 && (
        <ul className="suggest" role="listbox"><li style={{ padding: 10, color: "var(--haze)" }}>No hero called “{q.trim()}” in this patch’s data.</li></ul>
      )}
    </div>
  );
}
