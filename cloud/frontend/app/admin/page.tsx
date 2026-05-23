"use client";
/**
 * JobsmaticAI — Admin User Registry
 * Accessible only at app.jobsmaticai.com/admin
 * Shows all registered users, install status, onboarding step, and debug events.
 * Protected by ADMIN_SECRET header — never expose to public.
 */
import { useState, useEffect } from "react";

const API          = process.env.NEXT_PUBLIC_API_URL || "https://api.jobsmaticai.com";
const ADMIN_SECRET = process.env.NEXT_PUBLIC_ADMIN_SECRET || "";   // Set in Vercel env — not committed

type User = {
  id: string; user_id: string; email: string; full_name: string;
  signup_at: string; confirmed_at: string; onboarding_step: string;
  agent_installed: boolean; agent_version: string; os_platform: string;
  ollama_model: string; last_active_at: string; install_error: string; notes: string;
};

type Stats = {
  total_signups: number; agent_installed: number; active_users: number;
  install_rate: string; by_platform: Record<string,number>; by_onboarding_step: Record<string,number>;
};

const stepColor: Record<string, string> = {
  registered:  "#BA7517",
  downloading: "#378ADD",
  installing:  "#378ADD",
  active:      "#1D9E75",
  error:       "#E24B4A",
};

function fmt(iso: string) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString();
}

export default function AdminPage() {
  const [users, setUsers]       = useState<User[]>([]);
  const [stats, setStats]       = useState<Stats | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [events, setEvents]     = useState<any[]>([]);
  const [loading, setLoading]   = useState(true);
  const [search, setSearch]     = useState("");
  const [filter, setFilter]     = useState("all");

  async function load() {
    setLoading(true);
    const headers = { "x-admin-secret": ADMIN_SECRET };
    const [uRes, sRes] = await Promise.all([
      fetch(`${API}/admin/users`, { headers }),
      fetch(`${API}/admin/stats`, { headers }),
    ]);
    if (uRes.ok) setUsers(await uRes.json());
    if (sRes.ok) setStats(await sRes.json());
    setLoading(false);
  }

  async function loadEvents(userId: string) {
    const r = await fetch(`${API}/admin/users/${userId}/events`,
      { headers: { "x-admin-secret": ADMIN_SECRET } });
    if (r.ok) setEvents(await r.json());
  }

  async function addNote(userId: string, note: string) {
    await fetch(`${API}/admin/users/${userId}/note?note=${encodeURIComponent(note)}`,
      { method: "PATCH", headers: { "x-admin-secret": ADMIN_SECRET } });
    await load();
  }

  useEffect(() => { load(); }, []);

  const filtered = users.filter(u => {
    const matchSearch = search === "" ||
      u.email?.toLowerCase().includes(search.toLowerCase()) ||
      u.full_name?.toLowerCase().includes(search.toLowerCase());
    const matchFilter = filter === "all" || u.onboarding_step === filter;
    return matchSearch && matchFilter;
  });

  if (loading) return (
    <div style={{ padding: "2rem", textAlign: "center", fontFamily: "var(--font-sans)",
                  color: "var(--color-text-secondary)" }}>Loading user registry...</div>
  );

  return (
    <div style={{ fontFamily: "var(--font-sans)", padding: "1.5rem", maxWidth: 1200, margin: "0 auto" }}>
      <h1 style={{ fontSize: 20, fontWeight: 600, marginBottom: "0.25rem" }}>
        JobsmaticAI — User Registry
      </h1>
      <p style={{ fontSize: 12, color: "var(--color-text-secondary)", marginBottom: "1.5rem" }}>
        Admin view · api.jobsmaticai.com/admin · Not visible to users
      </p>

      {/* Stats row */}
      {stats && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(5, 1fr)", gap: 8, marginBottom: "1.5rem" }}>
          {[
            ["Total signups",    stats.total_signups],
            ["Agent installed",  stats.agent_installed],
            ["Active users",     stats.active_users],
            ["Install rate",     stats.install_rate],
            ["macOS users",      stats.by_platform["mac"] || 0],
          ].map(([label, value]) => (
            <div key={label as string} style={{ background: "var(--color-background-secondary)",
                          borderRadius: 10, padding: "12px 14px" }}>
              <div style={{ fontSize: 22, fontWeight: 500, color: "var(--color-text-primary)" }}>{value}</div>
              <div style={{ fontSize: 11, color: "var(--color-text-secondary)", marginTop: 2 }}>{label}</div>
            </div>
          ))}
        </div>
      )}

      {/* Filters */}
      <div style={{ display: "flex", gap: 8, marginBottom: "1rem", alignItems: "center" }}>
        <input value={search} onChange={e => setSearch(e.target.value)}
          placeholder="Search by email or name..."
          style={{ flex: 1, padding: "7px 12px", borderRadius: 8, fontSize: 13,
                   border: "0.5px solid var(--color-border-tertiary)",
                   background: "var(--color-background-primary)", color: "var(--color-text-primary)" }} />
        {["all", "registered", "downloading", "installing", "active"].map(f => (
          <button key={f} onClick={() => setFilter(f)}
            style={{ padding: "6px 12px", borderRadius: 20, fontSize: 11, cursor: "pointer",
                     fontWeight: filter === f ? 500 : 400,
                     background: filter === f ? "var(--color-background-primary)" : "transparent",
                     border: `0.5px solid ${filter === f ? "var(--color-border-secondary)" : "var(--color-border-tertiary)"}` }}>
            {f}
          </button>
        ))}
        <button onClick={load} style={{ padding: "6px 12px", borderRadius: 8, fontSize: 12, cursor: "pointer" }}>
          Refresh
        </button>
      </div>

      {/* Users table */}
      <div style={{ background: "var(--color-background-primary)", border: "0.5px solid var(--color-border-tertiary)",
                    borderRadius: 12, overflow: "hidden", marginBottom: "1.5rem" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
          <thead>
            <tr style={{ borderBottom: "0.5px solid var(--color-border-tertiary)",
                         background: "var(--color-background-secondary)" }}>
              {["Email", "Name", "Signed up", "Step", "OS", "Model", "Last active", "Error", ""].map(h => (
                <th key={h} style={{ padding: "8px 12px", textAlign: "left", fontWeight: 500,
                                     color: "var(--color-text-secondary)", fontSize: 11 }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map(u => (
              <tr key={u.user_id}
                style={{ borderBottom: "0.5px solid var(--color-border-tertiary)",
                         background: selected === u.user_id ? "var(--color-background-secondary)" : "transparent",
                         cursor: "pointer" }}
                onClick={() => { setSelected(u.user_id); loadEvents(u.user_id); }}>
                <td style={{ padding: "8px 12px", color: "var(--color-text-primary)" }}>{u.email}</td>
                <td style={{ padding: "8px 12px", color: "var(--color-text-secondary)" }}>{u.full_name || "—"}</td>
                <td style={{ padding: "8px 12px", color: "var(--color-text-secondary)", whiteSpace: "nowrap" }}>
                  {fmt(u.signup_at).split(",")[0]}
                </td>
                <td style={{ padding: "8px 12px" }}>
                  <span style={{ fontSize: 10, fontWeight: 500, padding: "2px 8px", borderRadius: 20,
                    background: `${stepColor[u.onboarding_step] || "#888"}22`,
                    color: stepColor[u.onboarding_step] || "#888" }}>
                    {u.onboarding_step || "registered"}
                  </span>
                </td>
                <td style={{ padding: "8px 12px", color: "var(--color-text-secondary)" }}>{u.os_platform || "—"}</td>
                <td style={{ padding: "8px 12px", color: "var(--color-text-secondary)" }}>{u.ollama_model || "—"}</td>
                <td style={{ padding: "8px 12px", color: "var(--color-text-secondary)", whiteSpace: "nowrap" }}>
                  {u.last_active_at ? fmt(u.last_active_at).split(",")[0] : "—"}
                </td>
                <td style={{ padding: "8px 12px", color: "#E24B4A", maxWidth: 160,
                             overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {u.install_error || ""}
                </td>
                <td style={{ padding: "8px 12px" }}>
                  <button onClick={e => { e.stopPropagation(); loadEvents(u.user_id); setSelected(u.user_id); }}
                    style={{ fontSize: 11, padding: "3px 8px", borderRadius: 6, cursor: "pointer" }}>
                    Debug →
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {filtered.length === 0 && (
          <div style={{ padding: "2rem", textAlign: "center", color: "var(--color-text-secondary)", fontSize: 13 }}>
            No users found
          </div>
        )}
      </div>

      {/* Event log panel */}
      {selected && (
        <div style={{ background: "var(--color-background-primary)", border: "0.5px solid var(--color-border-tertiary)",
                      borderRadius: 12, padding: "1rem" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <div style={{ fontSize: 13, fontWeight: 500 }}>
              Install event log — {users.find(u => u.user_id === selected)?.email}
            </div>
            <button onClick={() => setSelected(null)} style={{ fontSize: 11, cursor: "pointer",
              padding: "3px 8px", borderRadius: 6 }}>Close</button>
          </div>
          {events.length === 0
            ? <div style={{ fontSize: 12, color: "var(--color-text-secondary)" }}>No events logged yet</div>
            : events.map((e, i) => (
              <div key={i} style={{ display: "flex", gap: 10, padding: "5px 0",
                                    borderBottom: "0.5px solid var(--color-border-tertiary)",
                                    fontSize: 12 }}>
                <span style={{ color: "var(--color-text-tertiary)", whiteSpace: "nowrap", minWidth: 160 }}>
                  {fmt(e.created_at)}
                </span>
                <span style={{ fontWeight: 500, color: "var(--color-text-primary)", minWidth: 160 }}>
                  {e.event}
                </span>
                <span style={{ color: "var(--color-text-secondary)" }}>
                  {Object.keys(e.detail || {}).length > 0 ? JSON.stringify(e.detail) : ""}
                </span>
              </div>
            ))
          }
          <div style={{ marginTop: 12 }}>
            <input placeholder="Add admin note..."
              onKeyDown={async e => {
                if (e.key === "Enter") {
                  await addNote(selected, (e.target as HTMLInputElement).value);
                  (e.target as HTMLInputElement).value = "";
                }
              }}
              style={{ width: "100%", padding: "7px 12px", borderRadius: 8, fontSize: 12,
                       border: "0.5px solid var(--color-border-tertiary)",
                       background: "var(--color-background-secondary)",
                       color: "var(--color-text-primary)" }} />
            <div style={{ fontSize: 11, color: "var(--color-text-tertiary)", marginTop: 4 }}>
              Press Enter to save note · Visible to admin only
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
