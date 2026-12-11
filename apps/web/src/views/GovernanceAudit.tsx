import { useCallback, useEffect, useState } from "react";

import {
  AlertTriangle,
  Building2,
  Hourglass,
  Loader2,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  apiClient,
  type AuditLogItem,
  type Identity,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const ACTION_FILTERS: { value: string; label: string }[] = [
  { value: "all", label: "All" },
  { value: "agent.chat", label: "Agent Chat" },
  { value: "rag.asked", label: "RAG Asked" },
  { value: "document.ingested", label: "Document Ingested" },
];

function shortId(value: string | null): string {
  return value ? value.slice(0, 8) : "—";
}

function detailString(
  details: Record<string, unknown>,
  key: string,
): string | null {
  const value = details[key];
  return typeof value === "string" && value ? value : null;
}

function detailBool(
  details: Record<string, unknown>,
  key: string,
): boolean | null {
  const value = details[key];
  return typeof value === "boolean" ? value : null;
}

interface GovernanceAuditProps {
  authEpoch: number;
  identity: Identity | null;
  apiOnline: boolean | null;
  dbReady: boolean | null;
  onRequestElevation: () => void;
  onCountChange: (count: number) => void;
}

export default function GovernanceAudit({
  authEpoch,
  identity,
  apiOnline,
  dbReady,
  onRequestElevation,
  onCountChange,
}: GovernanceAuditProps) {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");

  const fetchLogs = useCallback(
    async (actionFilter: string) => {
      setLoading(true);
      setError(null);
      try {
        const items = await apiClient.listAuditLogs({
          action: actionFilter === "all" ? undefined : actionFilter,
          limit: 100,
          offset: 0,
        });
        setLogs(items);
        setForbidden(false);
        onCountChange(items.length);
      } catch (err) {
        setLogs([]);
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true);
          onCountChange(0);
        } else {
          setError(
            err instanceof ApiError
              ? `${err.detail}${err.status > 0 ? ` (HTTP ${err.status})` : ""}`
              : "Failed to load audit logs.",
          );
          onCountChange(0);
        }
      } finally {
        setLoading(false);
      }
    },
    [onCountChange],
  );

  useEffect(() => {
    void fetchLogs(filter);
  }, [authEpoch, fetchLogs, filter]);

  const rolesText =
    identity && identity.roles.length > 0
      ? identity.roles.join(", ")
      : "member";

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-6 py-6">
      <section
        aria-label="System telemetry"
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        <article className="flex flex-col justify-between gap-2 rounded-md border border-border bg-surface p-4">
          <div className="flex items-center justify-between">
            <span className="text-label-sm text-ink-muted">API Gateway</span>
            <span
              className={cn(
                "size-2 rounded-full",
                apiOnline === null
                  ? "bg-slate"
                  : apiOnline
                    ? "bg-emerald"
                    : "bg-rose",
              )}
            />
          </div>
          <p className="font-mono text-mono-md text-on-surface">
            {apiOnline === null
              ? "API: Checking…"
              : apiOnline
                ? "API: Online"
                : "API: Offline"}
          </p>
          <span className="font-mono text-mono-sm tabular-nums text-ink-secondary">
            FastAPI · /api/v1
          </span>
        </article>

        <article className="flex flex-col justify-between gap-2 rounded-md border border-border bg-surface p-4">
          <div className="flex items-center justify-between">
            <span className="text-label-sm text-ink-muted">Vector Store</span>
            <span
              className={cn(
                "size-2 rounded-full",
                dbReady === null
                  ? "bg-slate"
                  : dbReady
                    ? "bg-emerald"
                    : "bg-rose",
              )}
            />
          </div>
          <p className="font-mono text-mono-md text-on-surface">
            {dbReady === null
              ? "pgvector: Checking…"
              : dbReady
                ? "pgvector: Ready"
                : "pgvector: Unavailable"}
          </p>
          <span className="font-mono text-mono-sm tabular-nums text-ink-secondary">
            384-dim · HNSW cosine
          </span>
        </article>

        <article className="flex flex-col justify-between gap-2 rounded-md border border-border bg-surface p-4">
          <div className="flex items-center justify-between">
            <span className="text-label-sm text-ink-muted">Active Tenant</span>
            <Building2 className="size-4 text-ink-muted" />
          </div>
          <p className="truncate text-label-lg text-on-surface">
            {identity?.email ?? "Development tenant"}
          </p>
          <span className="font-mono text-mono-sm text-ink-secondary">
            org {shortId(identity?.org_id ?? null)}
          </span>
        </article>

        <article className="flex flex-col justify-between gap-2 rounded-md border border-border bg-surface p-4">
          <div className="flex items-center justify-between">
            <span className="text-label-sm text-ink-muted">RBAC Mode</span>
            <ShieldCheck className="size-4 text-primary" />
          </div>
          <p className="text-label-lg text-on-surface">Enforced · Strict</p>
          <span className="font-mono text-mono-sm text-ink-secondary">
            roles: {rolesText}
          </span>
        </article>
      </section>

      {forbidden ? (
        <section className="rounded-md border border-border bg-surface p-6">
          <div className="mx-auto flex max-w-lg flex-col items-center gap-4 rounded-md border border-border bg-surface-canvas p-8 text-center">
            <span className="flex size-10 items-center justify-center rounded-full border border-rose-border bg-rose-container text-on-rose-container">
              <ShieldAlert className="size-5" />
            </span>
            <div className="flex flex-col gap-1">
              <span className="font-mono text-mono-sm text-on-rose-container">
                HTTP 403 · ACCESS DENIED
              </span>
              <h2 className="text-headline-md text-on-surface">
                Governance &amp; Audit Restricted
              </h2>
              <p className="text-body-sm text-pretty text-ink-secondary">
                The active role (
                <span className="font-mono text-mono-sm text-on-surface">
                  {rolesText}
                </span>
                ) does not hold audit read permissions. Switch to{" "}
                <span className="font-mono text-mono-sm text-on-surface">
                  admin
                </span>{" "}
                or executive in the role switcher.
              </p>
            </div>
            <Button
              type="button"
              variant="outline"
              onClick={onRequestElevation}
              className="border-border bg-surface text-on-surface hover:bg-surface-subtle"
            >
              Switch to Admin
            </Button>
          </div>
        </section>
      ) : (
        <section className="overflow-hidden rounded-md border border-border bg-surface">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-6 py-4">
            <div>
              <h2 className="text-headline-md text-on-surface">
                Compliance Audit Trail
              </h2>
              <p className="text-body-sm text-ink-muted">
                Deterministic log of agent routes, RBAC checks, and
                human-in-the-loop gates for your organization.
              </p>
            </div>
            <div
              className="flex flex-wrap items-center gap-1.5"
              role="group"
              aria-label="Filter audit events by action"
            >
              {ACTION_FILTERS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={filter === option.value}
                  onClick={() => setFilter(option.value)}
                  className={cn(
                    "rounded border px-3 py-1 text-label-md transition-colors duration-100",
                    filter === option.value
                      ? "border-border bg-primary-container font-semibold text-on-primary-container"
                      : "border-border bg-surface text-ink-secondary hover:bg-surface-subtle",
                  )}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </header>

          {error ? (
            <p className="m-4 flex items-center gap-2 rounded border border-rose-border bg-rose-container px-3 py-2 text-body-sm text-on-rose-container">
              <AlertTriangle className="size-4 shrink-0" />
              {error}
            </p>
          ) : null}

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-border bg-surface-canvas">
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Timestamp</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">User</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Action</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Routed Agent</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Approval Flag</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Resource ID</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {loading ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-6 text-center text-body-sm text-ink-muted">
                      <Loader2 className="mr-2 inline size-4 animate-spin" />
                      Loading audit logs…
                    </td>
                  </tr>
                ) : logs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-6 text-center text-body-sm text-ink-muted">
                      No audit events match this filter yet.
                    </td>
                  </tr>
                ) : (
                  logs.map((log) => {
                    const requiresApproval = detailBool(
                      log.details_json,
                      "requires_approval",
                    );
                    const selectedAgent = detailString(
                      log.details_json,
                      "selected_agent",
                    );
                    return (
                      <tr
                        key={log.id}
                        className="transition-colors duration-100 hover:bg-surface-canvas"
                      >
                        <td className="px-4 py-3 font-mono text-mono-sm whitespace-nowrap tabular-nums text-ink-secondary">
                          {log.created_at}
                        </td>
                        <td className="px-4 py-3 font-mono text-mono-sm text-on-surface">
                          {shortId(log.user_id)}
                        </td>
                        <td className="px-4 py-3 text-label-md text-on-surface">
                          {log.action}
                        </td>
                        <td className="px-4 py-3">
                          <span className="inline-flex items-center rounded border border-border bg-surface-canvas px-2 py-0.5 font-mono text-mono-sm text-on-surface">
                            @router -&gt; {selectedAgent ?? log.resource_type}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          {requiresApproval === true ? (
                            <Badge variant="amber">
                              <Hourglass />
                              requires_approval: true
                            </Badge>
                          ) : requiresApproval === false ? (
                            <Badge variant="emerald">auto_approved</Badge>
                          ) : (
                            <Badge variant="slate">—</Badge>
                          )}
                        </td>
                        <td className="px-4 py-3 font-mono text-mono-sm tabular-nums text-ink-secondary">
                          {shortId(log.resource_id)}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
