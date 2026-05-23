"use client";
/**
 * JobsmaticAI — Post-Registration Onboarding Page
 * Shown immediately after email confirmation.
 * Guides user through: detect OS → download installer → run it →
 * tracks progress in real time → redirects to dashboard when agent is up.
 */
import { useState, useEffect, useCallback } from "react";

const API = process.env.NEXT_PUBLIC_API_URL || "https://api.jobsmaticai.com";
const AGENT_URL = "https://localhost:7432";
const POLL_MS = 4000; // Check agent every 4 seconds

type Step = "welcome" | "downloading" | "installing" | "cert" | "done" | "error";
type OS = "mac" | "linux" | "windows" | "unknown";

function detectOS(): OS {
  if (typeof navigator === "undefined") return "unknown";
  const ua = navigator.userAgent.toLowerCase();
  if (ua.includes("mac"))     return "mac";
  if (ua.includes("linux"))   return "linux";
  if (ua.includes("win"))     return "windows";
  return "unknown";
}

const STEPS = [
  { key: "welcome",     label: "Account created",   done: true  },
  { key: "downloading", label: "Download installer", done: false },
  { key: "installing",  label: "Install agent + AI", done: false },
  { key: "cert",        label: "Trust certificate",  done: false },
  { key: "done",        label: "Open dashboard",     done: false },
];

export default function OnboardingPage() {
  const [step, setStep]       = useState<Step>("welcome");
  const [os, setOs]           = useState<OS>("unknown");
  const [userId, setUserId]   = useState<string>("");
  const [agentUp, setAgentUp] = useState(false);
  const [copied, setCopied]   = useState(false);
  const [errMsg, setErrMsg]   = useState("");

  // Detect OS + get user from Supabase session on mount
  useEffect(() => {
    setOs(detectOS());
    // In real app: import { createClient } from '@supabase/supabase-js'
    // const { data } = await supabase.auth.getUser()
    // setUserId(data.user?.id || "")
    const stored = localStorage.getItem("jobsmaticai_user_id");
    if (stored) setUserId(stored);
  }, []);

  // Poll the local agent to detect when it comes up
  const pollAgent = useCallback(async () => {
    try {
      const r = await fetch(`${AGENT_URL}/health`, { mode: "cors" });
      if (r.ok) {
        setAgentUp(true);
        setStep("done");
        if (userId) {
          await fetch(`${API}/onboarding/progress`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ user_id: userId, step: "active", agent_installed: true }),
          });
        }
      }
    } catch { /* agent not up yet */ }
  }, [userId]);

  useEffect(() => {
    if (step !== "installing" && step !== "cert") return;
    const interval = setInterval(pollAgent, POLL_MS);
    return () => clearInterval(interval);
  }, [step, pollAgent]);

  async function reportProgress(s: string, extra: object = {}) {
    if (!userId) return;
    await fetch(`${API}/onboarding/progress`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, step: s, os_platform: os, ...extra }),
    }).catch(() => {});
  }

  async function handleDownload() {
    setStep("downloading");
    await reportProgress("downloading");
    // Trigger install script download
    const a = document.createElement("a");
    a.href = `${API}/install.sh`;
    a.download = "jobsmaticai_install.sh";
    a.click();
    setTimeout(() => setStep("installing"), 800);
    await reportProgress("installing");
  }

  async function copyCommand() {
    const cmd = os === "windows"
      ? `# Windows not yet supported — use WSL2 or ask for the Windows installer`
      : `curl -sSL ${API}/install.sh | bash`;
    await navigator.clipboard.writeText(cmd);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
    setStep("installing");
    await reportProgress("installing");
  }

  const stepIndex = STEPS.findIndex(s => s.key === step);

  return (
    <div style={{ minHeight: "100vh", background: "var(--color-background-secondary)",
                  display: "flex", alignItems: "center", justifyContent: "center",
                  fontFamily: "var(--font-sans)", padding: "2rem" }}>
      <div style={{ width: "100%", maxWidth: 560 }}>

        {/* Header */}
        <div style={{ textAlign: "center", marginBottom: "2rem" }}>
          <div style={{ fontSize: 32, marginBottom: 8 }}>🚀</div>
          <h1 style={{ fontSize: 22, fontWeight: 600, color: "var(--color-text-primary)", margin: 0 }}>
            Welcome to JobsmaticAI
          </h1>
          <p style={{ fontSize: 13, color: "var(--color-text-secondary)", marginTop: 6 }}>
            Let's get your local AI agent set up — takes about 5 minutes
          </p>
        </div>

        {/* Progress steps */}
        <div style={{ display: "flex", justifyContent: "center", gap: 0,
                      marginBottom: "2rem", position: "relative" }}>
          {STEPS.map((s, i) => {
            const done    = i < stepIndex || step === "done";
            const active  = s.key === step;
            return (
              <div key={s.key} style={{ display: "flex", flexDirection: "column",
                                        alignItems: "center", flex: 1 }}>
                <div style={{ display: "flex", alignItems: "center", width: "100%" }}>
                  {i > 0 && <div style={{ flex: 1, height: 2,
                    background: done ? "#1D9E75" : "var(--color-border-tertiary)" }} />}
                  <div style={{ width: 28, height: 28, borderRadius: "50%",
                    background: done ? "#1D9E75" : active ? "var(--color-background-primary)" : "var(--color-background-secondary)",
                    border: `2px solid ${done ? "#1D9E75" : active ? "var(--color-text-primary)" : "var(--color-border-tertiary)"}`,
                    display: "flex", alignItems: "center", justifyContent: "center",
                    fontSize: 12, fontWeight: 500, flexShrink: 0,
                    color: done ? "white" : active ? "var(--color-text-primary)" : "var(--color-text-tertiary)" }}>
                    {done ? "✓" : i + 1}
                  </div>
                  {i < STEPS.length - 1 && <div style={{ flex: 1, height: 2,
                    background: done ? "#1D9E75" : "var(--color-border-tertiary)" }} />}
                </div>
                <div style={{ fontSize: 10, color: done ? "#1D9E75" : active ? "var(--color-text-primary)" : "var(--color-text-tertiary)",
                              marginTop: 4, textAlign: "center", fontWeight: active ? 500 : 400 }}>
                  {s.label}
                </div>
              </div>
            );
          })}
        </div>

        {/* Main card */}
        <div style={{ background: "var(--color-background-primary)",
                      border: "0.5px solid var(--color-border-tertiary)",
                      borderRadius: 12, padding: "1.5rem" }}>

          {/* ── Step: Welcome ── */}
          {step === "welcome" && (
            <div>
              <h2 style={{ fontSize: 16, fontWeight: 500, marginBottom: 8 }}>
                How it works
              </h2>
              <div style={{ display: "flex", flexDirection: "column", gap: 10, marginBottom: 20 }}>
                {[
                  ["🤖", "Local AI model", "Downloads Llama 3.1 8B to your laptop. Your resume never leaves your machine."],
                  ["🗄️", "Local database", "All your data stored encrypted on your laptop. Zero cloud storage."],
                  ["📋", "Daily automation", "Applies to jobs every morning while you sleep. Catch-up if you were offline."],
                  ["🔒", "mTLS security",   "Only jobsmaticai.com can talk to your local agent. Localhost-bound."],
                ].map(([icon, title, desc]) => (
                  <div key={title as string} style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
                    <span style={{ fontSize: 18, flexShrink: 0 }}>{icon}</span>
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 500, color: "var(--color-text-primary)" }}>{title}</div>
                      <div style={{ fontSize: 11, color: "var(--color-text-secondary)", lineHeight: 1.5 }}>{desc}</div>
                    </div>
                  </div>
                ))}
              </div>
              <div style={{ background: "var(--color-background-secondary)", borderRadius: 8,
                            padding: "10px 12px", marginBottom: 16, fontSize: 11,
                            color: "var(--color-text-secondary)" }}>
                <strong style={{ color: "var(--color-text-primary)" }}>Detected OS:</strong>{" "}
                {os === "mac" ? "macOS ✓" : os === "linux" ? "Linux ✓" : os === "windows" ? "Windows (WSL2 required)" : "Unknown"}
                &nbsp;·&nbsp;
                <strong style={{ color: "var(--color-text-primary)" }}>RAM needed:</strong> ~6 GB for AI model
              </div>
              <button onClick={handleDownload} style={{ width: "100%", padding: "12px",
                fontSize: 14, fontWeight: 500, cursor: "pointer", borderRadius: 8 }}>
                Download & install the agent →
              </button>
            </div>
          )}

          {/* ── Step: Downloading ── */}
          {step === "downloading" && (
            <div style={{ textAlign: "center", padding: "1rem 0" }}>
              <div style={{ fontSize: 32, marginBottom: 12 }}>⬇️</div>
              <h2 style={{ fontSize: 16, fontWeight: 500, marginBottom: 8 }}>Downloading installer...</h2>
              <p style={{ fontSize: 12, color: "var(--color-text-secondary)", marginBottom: 16 }}>
                Check your Downloads folder for <code>jobsmaticai_install.sh</code>
              </p>
            </div>
          )}

          {/* ── Step: Installing ── */}
          {step === "installing" && (
            <div>
              <h2 style={{ fontSize: 16, fontWeight: 500, marginBottom: 6 }}>
                Run the installer in your terminal
              </h2>
              <p style={{ fontSize: 12, color: "var(--color-text-secondary)", marginBottom: 12 }}>
                Open Terminal and run one of these commands:
              </p>
              <div style={{ background: "var(--color-background-secondary)", borderRadius: 8,
                            padding: "10px 14px", fontFamily: "monospace", fontSize: 12,
                            color: "var(--color-text-primary)", marginBottom: 8,
                            display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span>curl -sSL {API}/install.sh | bash</span>
                <button onClick={copyCommand} style={{ fontSize: 11, padding: "3px 8px",
                  borderRadius: 6, cursor: "pointer" }}>
                  {copied ? "Copied ✓" : "Copy"}
                </button>
              </div>
              <p style={{ fontSize: 11, color: "var(--color-text-secondary)", marginBottom: 16 }}>
                This will: install Ollama → download Llama 3.1 8B (~5GB) → start the agent →
                generate security certificates. Takes 5–10 minutes depending on your connection.
              </p>

              {/* Live status */}
              <div style={{ background: agentUp ? "#E1F5EE" : "var(--color-background-secondary)",
                            border: `0.5px solid ${agentUp ? "#1D9E75" : "var(--color-border-tertiary)"}`,
                            borderRadius: 8, padding: "10px 14px", fontSize: 12,
                            display: "flex", alignItems: "center", gap: 8 }}>
                <div style={{ width: 8, height: 8, borderRadius: "50%",
                              background: agentUp ? "#1D9E75" : "#BA7517",
                              animation: agentUp ? "none" : "pulse 1.5s infinite" }} />
                {agentUp
                  ? "✅ Agent detected! Redirecting..."
                  : "Waiting for agent to start... (checking every 4 seconds)"}
              </div>

              <div style={{ marginTop: 12, fontSize: 11, color: "var(--color-text-secondary)" }}>
                Already installed?{" "}
                <button onClick={() => setStep("cert")} style={{ background: "none", border: "none",
                  cursor: "pointer", color: "var(--color-text-info)", fontSize: 11, padding: 0 }}>
                  Skip to certificate step →
                </button>
              </div>
            </div>
          )}

          {/* ── Step: Certificate ── */}
          {step === "cert" && (
            <div>
              <h2 style={{ fontSize: 16, fontWeight: 500, marginBottom: 6 }}>
                Install the security certificate
              </h2>
              <p style={{ fontSize: 12, color: "var(--color-text-secondary)", marginBottom: 12 }}>
                This allows your browser to securely connect to the local agent.
                The certificate is tied to jobsmaticai.com — no other site can use it.
              </p>
              <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 16 }}>
                {[
                  ["1", "Find the cert file", "Open Finder/Files → go to ~/.jobsmaticai/certs/client.p12"],
                  ["2", "Double-click client.p12", "Your OS will prompt to install it"],
                  ["3", "Enter password", "Password is: jobsmaticai"],
                  ["4", "Trust the certificate", "On macOS: open Keychain → find JobsmaticAI-Browser → set to Always Trust"],
                ].map(([num, title, desc]) => (
                  <div key={num as string} style={{ display: "flex", gap: 10, alignItems: "flex-start",
                                   background: "var(--color-background-secondary)",
                                   borderRadius: 8, padding: "8px 10px" }}>
                    <div style={{ width: 20, height: 20, borderRadius: "50%",
                                  background: "var(--color-border-secondary)", display: "flex",
                                  alignItems: "center", justifyContent: "center",
                                  fontSize: 11, fontWeight: 500, flexShrink: 0 }}>{num}</div>
                    <div>
                      <div style={{ fontSize: 12, fontWeight: 500, color: "var(--color-text-primary)" }}>{title}</div>
                      <div style={{ fontSize: 11, color: "var(--color-text-secondary)" }}>{desc}</div>
                    </div>
                  </div>
                ))}
              </div>
              {agentUp
                ? <button onClick={() => setStep("done")} style={{ width: "100%", padding: 12,
                    fontSize: 14, fontWeight: 500, cursor: "pointer", borderRadius: 8 }}>
                    Open my dashboard →
                  </button>
                : <div style={{ fontSize: 12, color: "var(--color-text-secondary)", textAlign: "center" }}>
                    Still waiting for agent to start...
                  </div>
              }
            </div>
          )}

          {/* ── Step: Done ── */}
          {step === "done" && (
            <div style={{ textAlign: "center", padding: "1rem 0" }}>
              <div style={{ fontSize: 40, marginBottom: 12 }}>🎉</div>
              <h2 style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>You're all set!</h2>
              <p style={{ fontSize: 13, color: "var(--color-text-secondary)", marginBottom: 20 }}>
                Your local AI agent is running. Upload your resume to start applying.
              </p>
              <button onClick={() => window.location.href = "/dashboard"}
                style={{ width: "100%", padding: 14, fontSize: 15, fontWeight: 500,
                         cursor: "pointer", borderRadius: 8, background: "#1D9E75",
                         color: "white", border: "none" }}>
                Open dashboard →
              </button>
            </div>
          )}

          {/* ── Step: Error ── */}
          {step === "error" && (
            <div style={{ textAlign: "center", padding: "1rem 0" }}>
              <div style={{ fontSize: 32, marginBottom: 12 }}>⚠️</div>
              <h2 style={{ fontSize: 16, fontWeight: 500, marginBottom: 8 }}>Something went wrong</h2>
              <p style={{ fontSize: 12, color: "var(--color-text-secondary)", marginBottom: 12 }}>{errMsg}</p>
              <button onClick={() => setStep("welcome")} style={{ cursor: "pointer", borderRadius: 8, padding: "8px 16px" }}>
                Try again
              </button>
            </div>
          )}
        </div>

        {/* Footer */}
        <p style={{ textAlign: "center", fontSize: 11, color: "var(--color-text-tertiary)", marginTop: 16 }}>
          Need help? Email support@jobsmaticai.com · Your data never leaves your laptop
        </p>
      </div>

      <style>{`
        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.3; }
        }
      `}</style>
    </div>
  );
}
