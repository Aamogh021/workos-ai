import { useCallback, useEffect, useRef, useState } from "react";

import {
  ArrowRightLeft,
  Brain,
  ChevronsUpDown,
  Layers,
  Loader2,
  Plus,
  ShieldCheck,
  Terminal,
} from "lucide-react";

import { ApiError, apiClient, tokenStorage, type Citation, type Identity } from "@/lib/api";
import { cn } from "@/lib/utils";
import AiWorkspace from "@/views/AiWorkspace";
import CompanyBrain from "@/views/CompanyBrain";
import GovernanceAudit from "@/views/GovernanceAudit";

type View = "workspace" | "brain" | "governance";

interface DemoRole {
  id: string;
  email: string;
}

const DEMO_ROLES: DemoRole[] = [
  { id: "admin", email: "elena.vance@acmecorp.com" },
  { id: "engineering", email: "marcus.chen@acmecorp.com" },
  { id: "finance", email: "priya.nair@acmecorp.com" },
  { id: "hr", email: "david.okafor@acmecorp.com" },
  { id: "member", email: "alex.rivera@acmecorp.com" },
];

const ADMIN_ROLE = DEMO_ROLES[0] ?? { id: "admin", email: "admin@workos.local" };

function inferDemoRoleId(identity: Identity): string {
  for (const role of identity.roles) {
    if (DEMO_ROLES.some((demo) => demo.id === role)) {
      return role;
    }
  }
  return identity.roles[0] ?? "member";
}

function StatusPill({
  ready,
  readyLabel,
  downLabel,
  checkingLabel,
}: {
  ready: boolean | null;
  readyLabel: string;
  downLabel: string;
  checkingLabel: string;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1">
      <span
        className={cn(
          "size-2 rounded-full",
          ready === null ? "bg-slate" : ready ? "bg-emerald" : "bg-rose",
        )}
      />
      <span className="font-mono text-mono-sm text-on-surface">
        {ready === null ? checkingLabel : ready ? readyLabel : downLabel}
      </span>
    </span>
  );
}

export default function App() {
  const [view, setView] = useState<View>("workspace");
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [activeRoleId, setActiveRoleId] = useState("admin");
  const [switchingRole, setSwitchingRole] = useState(false);
  const [roleError, setRoleError] = useState<string | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [dbReady, setDbReady] = useState<boolean | null>(null);
  const [authEpoch, setAuthEpoch] = useState(0);
  const [documentsCount, setDocumentsCount] = useState<number | null>(null);
  const [auditCount, setAuditCount] = useState<number | null>(null);
  const [brainSearchQuery, setBrainSearchQuery] = useState("");
  const [brainSearchNonce, setBrainSearchNonce] = useState(0);
  const [composerFocusTick, setComposerFocusTick] = useState(0);
  const bootedRef = useRef(false);

  const switchToRole = useCallback(async (demoRole: DemoRole) => {
    setSwitchingRole(true);
    setRoleError(null);
    try {
      const tokenResponse = await apiClient.createDevToken({
        email: demoRole.email,
        roles: [demoRole.id],
      });
      tokenStorage.setToken(tokenResponse.access_token);
      const me = await apiClient.getMe();
      setIdentity(me);
      setActiveRoleId(inferDemoRoleId(me));
      setAuthEpoch((epoch) => epoch + 1);
    } catch (error) {
      setRoleError(
        error instanceof ApiError
          ? `${error.detail}${error.status > 0 ? ` (HTTP ${error.status})` : ""}`
          : "Role switch failed. Is the API running in development mode?",
      );
    } finally {
      setSwitchingRole(false);
    }
  }, []);

  // Bootstrap: restore a stored token's identity, otherwise mint the
  // default admin demo token so the UI works against a local backend.
  useEffect(() => {
    if (bootedRef.current) {
      return;
    }
    bootedRef.current = true;

    async function boot() {
      const existingToken = tokenStorage.getToken();
      if (existingToken) {
        try {
          const me = await apiClient.getMe();
          setIdentity(me);
          setActiveRoleId(inferDemoRoleId(me));
          return;
        } catch {
          tokenStorage.clearToken();
        }
      }
      await switchToRole(ADMIN_ROLE);
    }

    void boot();
  }, [switchToRole]);

  // Live API / pgvector status pills.
  useEffect(() => {
    let cancelled = false;

    async function checkHealth() {
      const [apiResult, dbResult] = await Promise.allSettled([
        apiClient.getHealth(),
        apiClient.getDbHealth(),
      ]);
      if (cancelled) {
        return;
      }
      setApiOnline(apiResult.status === "fulfilled");
      setDbReady(dbResult.status === "fulfilled");
    }

    void checkHealth();
    const interval = setInterval(() => void checkHealth(), 15_000);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  const handleDocumentsCount = useCallback((count: number) => {
    setDocumentsCount(count);
  }, []);

  const handleAuditCount = useCallback((count: number) => {
    setAuditCount(count);
  }, []);

  const handleCitationSelect = useCallback((citation: Citation) => {
    setBrainSearchQuery(citation.document_title);
    setBrainSearchNonce((nonce) => nonce + 1);
    setView("brain");
  }, []);

  const activeDemoRole =
    DEMO_ROLES.find((role) => role.id === activeRoleId) ?? ADMIN_ROLE;
  const displayEmail = identity?.email ?? activeDemoRole.email;
  const sessionLabel = identity?.user_id
    ? identity.user_id.slice(0, 8)
    : "anonymous";

  const navItems: {
    id: View;
    label: string;
    icon: typeof Terminal;
    badge: number | null;
  }[] = [
    { id: "workspace", label: "AI Workspace", icon: Terminal, badge: null },
    { id: "brain", label: "Company Brain", icon: Brain, badge: documentsCount },
    {
      id: "governance",
      label: "Governance & Audit",
      icon: ShieldCheck,
      badge: auditCount,
    },
  ];

  const viewTitles: Record<View, string> = {
    workspace: "AI Workspace",
    brain: "Company Brain",
    governance: "Governance & Audit",
  };

  return (
    <div className="flex min-h-screen bg-surface-canvas text-on-surface">
      <aside className="sticky top-0 flex h-screen w-[240px] shrink-0 flex-col justify-between border-r border-border bg-surface">
        <div>
          <div className="flex flex-col gap-3 border-b border-border px-4 pt-4 pb-3">
            <div className="flex items-center gap-2">
              <span className="flex size-7 shrink-0 items-center justify-center rounded bg-primary text-on-primary">
                <Layers className="size-4" />
              </span>
              <span className="text-headline-md text-on-surface">WorkOS AI</span>
            </div>
            <div className="flex items-center justify-between rounded border border-border bg-surface-canvas px-2 py-1">
              <span className="flex items-center gap-1 truncate">
                <span className="size-2 shrink-0 rounded-full bg-emerald" />
                <span className="truncate text-label-md text-on-surface">
                  {identity?.org_id
                    ? `Org ${identity.org_id.slice(0, 8)}`
                    : "Dev Organization"}
                </span>
              </span>
              <ChevronsUpDown className="size-4 shrink-0 text-ink-muted" />
            </div>
          </div>

          <nav aria-label="Primary navigation" className="flex flex-col gap-1 p-2">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = view === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={active ? "page" : undefined}
                  onClick={() => setView(item.id)}
                  className={cn(
                    "flex items-center justify-between rounded px-2 py-2 transition-colors duration-100 ease-out",
                    active
                      ? "bg-surface-subtle text-on-surface"
                      : "text-ink-secondary hover:bg-surface-subtle hover:text-on-surface",
                  )}
                >
                  <span className="flex items-center gap-2">
                    <Icon
                      className={cn(
                        "size-[18px] shrink-0",
                        active ? "text-primary" : "text-ink-muted",
                      )}
                    />
                    <span className="text-label-lg">{item.label}</span>
                  </span>
                  {item.badge !== null ? (
                    <span
                      role="status"
                      className={cn(
                        "inline-flex shrink-0 items-center justify-center rounded-full border px-2 py-0.5 font-mono text-mono-sm tabular-nums",
                        item.id === "governance"
                          ? "border-amber-border bg-amber-container text-on-amber-container"
                          : "border-border bg-surface-subtle text-on-surface",
                      )}
                    >
                      {item.badge}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="flex flex-col gap-2 border-t border-border p-4">
          <div className="flex items-center justify-between px-1">
            <span className="text-label-sm text-ink-muted">
              Demo Role Switcher
            </span>
            <span className="font-mono text-mono-sm text-ink-muted">RBAC</span>
          </div>

          <div className="flex w-full flex-col gap-1 rounded-md border border-border bg-surface-canvas p-2 text-left">
            <span className="flex items-center justify-between gap-1">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-primary-container px-2 py-0.5 text-on-primary-container">
                <span className="size-1.5 rounded-full bg-primary" />
                <span className="font-mono text-mono-sm">{activeRoleId}</span>
              </span>
              {switchingRole ? (
                <Loader2 className="size-4 animate-spin text-ink-muted" />
              ) : (
                <ArrowRightLeft className="size-4 text-ink-muted" />
              )}
            </span>
            <span className="truncate font-mono text-mono-sm text-ink-secondary">
              {displayEmail}
            </span>
          </div>

          <div
            className="flex flex-wrap gap-1 px-1"
            aria-label="Available demo roles"
          >
            {DEMO_ROLES.map((role) => (
              <button
                key={role.id}
                type="button"
                disabled={switchingRole}
                aria-pressed={activeRoleId === role.id}
                onClick={() => void switchToRole(role)}
                className={cn(
                  "rounded-full border px-2 py-0.5 font-mono text-mono-sm transition-colors duration-100 disabled:opacity-60",
                  activeRoleId === role.id
                    ? "border-border bg-primary-container text-on-primary-container"
                    : "border-border bg-surface-subtle text-ink-secondary hover:text-on-surface",
                )}
              >
                {role.id}
              </button>
            ))}
          </div>

          {roleError ? (
            <p className="rounded border border-rose-border bg-rose-container px-2 py-1.5 text-label-sm text-on-rose-container">
              {roleError}
            </p>
          ) : null}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-surface px-6">
          <div className="flex items-center gap-3">
            <h1 className="text-headline-md text-on-surface">
              {viewTitles[view]}
            </h1>
            <span className="font-mono text-mono-sm text-ink-muted">/</span>
            <span className="font-mono text-mono-sm tabular-nums text-ink-secondary">
              {sessionLabel}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <StatusPill
              ready={apiOnline}
              readyLabel="API: Online"
              downLabel="API: Offline"
              checkingLabel="API: Checking…"
            />
            <StatusPill
              ready={dbReady}
              readyLabel="pgvector: Ready"
              downLabel="pgvector: Down"
              checkingLabel="pgvector: Checking…"
            />
            <button
              type="button"
              onClick={() => {
                setView("workspace");
                setComposerFocusTick((tick) => tick + 1);
              }}
              className="inline-flex items-center justify-center gap-1.5 rounded bg-primary px-3 py-1.5 text-on-primary transition-colors duration-100 ease-out hover:bg-primary-hover"
            >
              <Plus className="size-4" />
              <span className="text-label-md">New Query</span>
            </button>
          </div>
        </header>

        <main className="min-w-0 flex-1">
          {view === "workspace" ? (
            <AiWorkspace
              identityEmail={displayEmail}
              focusTick={composerFocusTick}
              onCitationSelect={handleCitationSelect}
            />
          ) : view === "brain" ? (
            <CompanyBrain
              authEpoch={authEpoch}
              initialSearchQuery={brainSearchQuery}
              searchNonce={brainSearchNonce}
              onDocumentsCount={handleDocumentsCount}
            />
          ) : (
            <GovernanceAudit
              authEpoch={authEpoch}
              identity={identity}
              apiOnline={apiOnline}
              dbReady={dbReady}
              onRequestElevation={() => void switchToRole(ADMIN_ROLE)}
              onCountChange={handleAuditCount}
            />
          )}
        </main>
      </div>
    </div>
  );
}
