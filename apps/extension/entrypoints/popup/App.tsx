import { useCallback, useEffect, useState } from "react";

import {
  AlertTriangle,
  ArrowUp,
  CheckCircle2,
  FileText,
  Globe,
  Hourglass,
  Layers,
  Loader2,
  RefreshCw,
  Route,
  Save,
} from "lucide-react";

import {
  ApiError,
  apiClient,
  tokenStorage,
  type AgentChatResponse,
  type Identity,
} from "../../src/lib/api";
import {
  PENDING_SELECTION_PROMPT_KEY,
  buildAttachedContextMessage,
  getActiveTabPageContext,
  pageDomain,
  type PageContext,
} from "../../src/lib/page-context";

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

const ADMIN_ROLE = DEMO_ROLES[0] ?? {
  id: "admin",
  email: "admin@workos.local",
};

function inferDemoRoleId(identity: Identity): string {
  for (const role of identity.roles) {
    if (DEMO_ROLES.some((demo) => demo.id === role)) {
      return role;
    }
  }
  return identity.roles[0] ?? "member";
}

function agentLabel(selectedAgent: string | null): string {
  switch (selectedAgent) {
    case "knowledge":
      return "knowledge-agent";
    case "engineering":
      return "engineering-agent";
    case "finance":
      return "finance-agent";
    case "hr_executive":
      return "hr-executive";
    default:
      return "blocked";
  }
}

function slugify(value: string): string {
  const slug = value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
  return slug || "saved-page";
}

function errorDetail(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return `${error.detail}${error.status > 0 ? ` (HTTP ${error.status})` : ""}`;
  }
  return fallback;
}

export default function App() {
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [activeRoleId, setActiveRoleId] = useState("admin");
  const [switchingRole, setSwitchingRole] = useState(false);
  const [roleError, setRoleError] = useState<string | null>(null);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);

  const [pageContext, setPageContext] = useState<PageContext | null>(null);
  const [contextLoading, setContextLoading] = useState(false);
  const [attachContext, setAttachContext] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [prompt, setPrompt] = useState("");
  const [sending, setSending] = useState(false);
  const [response, setResponse] = useState<AgentChatResponse | null>(null);
  const [chatError, setChatError] = useState<string | null>(null);

  const switchToRole = useCallback(async (demoRole: DemoRole) => {
    setSwitchingRole(true);
    setRoleError(null);
    try {
      const tokenResponse = await apiClient.createDevToken({
        email: demoRole.email,
        roles: [demoRole.id],
      });
      await tokenStorage.setToken(tokenResponse.access_token);
      const me = await apiClient.getMe();
      setIdentity(me);
      setActiveRoleId(inferDemoRoleId(me));
    } catch (error) {
      setRoleError(errorDetail(error, "Role switch failed."));
    } finally {
      setSwitchingRole(false);
    }
  }, []);

  const loadContext = useCallback(async () => {
    setContextLoading(true);
    try {
      const context = await getActiveTabPageContext();
      setPageContext(context);
      return context;
    } finally {
      setContextLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function boot() {
      // API status.
      try {
        await apiClient.getHealth();
        if (!cancelled) setApiOnline(true);
      } catch {
        if (!cancelled) setApiOnline(false);
      }

      // Identity: restore stored token, otherwise mint the admin demo token.
      const existingToken = await tokenStorage.getToken();
      if (existingToken) {
        try {
          const me = await apiClient.getMe();
          if (!cancelled) {
            setIdentity(me);
            setActiveRoleId(inferDemoRoleId(me));
          }
        } catch {
          await tokenStorage.clearToken();
          if (!cancelled) await switchToRole(ADMIN_ROLE);
        }
      } else if (!cancelled) {
        await switchToRole(ADMIN_ROLE);
      }

      // Pending selection prompt from the context menu.
      if (
        !cancelled &&
        typeof chrome !== "undefined" &&
        chrome.storage?.local
      ) {
        try {
          const stored = await chrome.storage.local.get(
            PENDING_SELECTION_PROMPT_KEY,
          );
          const pending = stored[PENDING_SELECTION_PROMPT_KEY];
          if (typeof pending === "string" && pending) {
            setPrompt(pending);
            setAttachContext(false);
            await chrome.storage.local.remove(PENDING_SELECTION_PROMPT_KEY);
          }
        } catch {
          // Storage unavailable; ignore.
        }
      }

      if (!cancelled) {
        await loadContext();
      }
    }

    void boot();
    return () => {
      cancelled = true;
    };
  }, [loadContext, switchToRole]);

  async function handleSavePage() {
    setSaving(true);
    setSaveError(null);
    setSaveMessage(null);
    try {
      const context = (await loadContext()) ?? pageContext;
      const text = context?.selection.trim() || context?.textContent.trim();
      if (!context || !text) {
        setSaveError(
          "No readable page text was found on the active tab (restricted pages cannot be captured).",
        );
        return;
      }
      const title =
        context.title.trim() || pageDomain(context.url) || "Saved page";
      const result = await apiClient.ingestTextDocument({
        title,
        text,
        filename: `${slugify(title)}.txt`,
        visibility: "org",
        allowedRoles: [],
      });
      setSaveMessage(
        `Saved to Company Brain · ${result.chunk_count} chunks · ${result.status}`,
      );
    } catch (error) {
      setSaveError(errorDetail(error, "Failed to save page."));
    } finally {
      setSaving(false);
    }
  }

  async function handleSend(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed || sending) {
      return;
    }
    setSending(true);
    setChatError(null);
    setResponse(null);
    try {
      const message =
        attachContext && pageContext
          ? buildAttachedContextMessage(trimmed, pageContext)
          : trimmed;
      const result = await apiClient.chatAgent({ message, top_k: 5 });
      setResponse(result);
    } catch (error) {
      setChatError(errorDetail(error, "Agent request failed."));
    } finally {
      setSending(false);
    }
  }

  const activeDemoRole =
    DEMO_ROLES.find((role) => role.id === activeRoleId) ?? ADMIN_ROLE;
  const displayEmail = identity?.email ?? activeDemoRole.email;
  const domain = pageContext ? pageDomain(pageContext.url) : "";
  const contextTextLength =
    pageContext?.selection.length || pageContext?.textContent.length || 0;

  return (
    <div className="wo-popup">
      <header className="wo-header">
        <span className="wo-brand">
          <span className="wo-brand-mark">
            <Layers className="size-4" />
          </span>
          WorkOS AI
        </span>
        <span className="wo-status">
          <span
            className={
              apiOnline === null
                ? "wo-dot"
                : apiOnline
                  ? "wo-dot wo-dot--online"
                  : "wo-dot wo-dot--offline"
            }
          />
          {apiOnline === null
            ? "Checking…"
            : apiOnline
              ? "API: Online"
              : "API: Offline"}
        </span>
      </header>

      <section className="wo-card" aria-label="Demo role switcher">
        <span className="wo-label">Demo Role Switcher · RBAC</span>
        <div className="wo-role-row">
          {DEMO_ROLES.map((role) => (
            <button
              key={role.id}
              type="button"
              disabled={switchingRole}
              aria-pressed={activeRoleId === role.id}
              onClick={() => void switchToRole(role)}
              className="wo-role-pill"
            >
              {role.id}
            </button>
          ))}
        </div>
        <p className="wo-mono" style={{ margin: "8px 0 0", color: "#52525b" }}>
          {switchingRole ? "switching…" : displayEmail}
        </p>
        {roleError ? <p className="wo-error-text">{roleError}</p> : null}
      </section>

      <section className="wo-card" aria-label="Active page context">
        <div className="wo-context-head">
          <div style={{ minWidth: 0 }}>
            <span className="wo-label">Active Page</span>
            <p className="wo-context-title" style={{ margin: "2px 0 0" }}>
              <Globe
                className="mr-1 inline size-3.5 align-[-2px] text-ink-muted"
                style={{ verticalAlign: "-2px" }}
              />
              {contextLoading
                ? "Loading page context…"
                : pageContext?.title || domain || "No active tab detected"}
            </p>
            {domain ? <p className="wo-context-domain">{domain}</p> : null}
          </div>
          <button
            type="button"
            className="wo-icon-btn"
            aria-label="Refresh page context"
            onClick={() => void loadContext()}
          >
            {contextLoading ? (
              <Loader2 className="wo-spin size-4" />
            ) : (
              <RefreshCw className="size-4" />
            )}
          </button>
        </div>

        <label className="wo-toggle-row">
          <input
            type="checkbox"
            checked={attachContext}
            onChange={(event) => setAttachContext(event.target.checked)}
          />
          Attach page context to prompts
          <span className="wo-mono" style={{ color: "#71717a" }}>
            {contextTextLength > 0
              ? `${contextTextLength.toLocaleString()} chars`
              : "no text captured"}
          </span>
        </label>

        <button
          type="button"
          className="wo-btn-secondary"
          style={{ width: "100%", marginTop: 10 }}
          disabled={saving}
          onClick={() => void handleSavePage()}
        >
          {saving ? (
            <Loader2 className="wo-spin size-4" />
          ) : (
            <Save className="size-4" />
          )}
          Save to Company Brain
        </button>
        {saveMessage ? (
          <p className="wo-success-text" style={{ margin: "8px 0 0" }}>
            <CheckCircle2 className="mr-1 inline size-3.5 align-[-2px]" />
            {saveMessage}
          </p>
        ) : null}
        {saveError ? (
          <p className="wo-error-text" style={{ margin: "8px 0 0" }}>
            {saveError}
          </p>
        ) : null}
      </section>

      <section className="wo-card" aria-label="Ask WorkOS AI">
        <form
          onSubmit={handleSend}
          style={{ display: "flex", flexDirection: "column", gap: 8 }}
        >
          <label htmlFor="wo-prompt" className="wo-label">
            Ask WorkOS AI
          </label>
          <textarea
            id="wo-prompt"
            className="wo-textarea"
            rows={3}
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="Ask about this page, or anything across Engineering, Finance, HR, or Company Brain…"
          />
          <button
            type="submit"
            className="wo-btn-primary"
            disabled={sending || !prompt.trim()}
          >
            {sending ? (
              <Loader2 className="wo-spin size-4" />
            ) : (
              <ArrowUp className="size-4" />
            )}
            Send Query
          </button>
        </form>

        {chatError ? (
          <p className="wo-banner-rose wo-error-text" style={{ margin: "10px 0 0" }}>
            {chatError}
          </p>
        ) : null}

        {response ? (
          <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              <span className="wo-pill wo-pill--route">
                <Route className="size-3.5" style={{ color: "#4f46e5" }} />
                @router -&gt; {agentLabel(response.selected_agent)}
              </span>
              {response.requires_approval ? (
                <span className="wo-pill wo-pill--amber">
                  <Hourglass className="size-3.5" />
                  Approval Required
                </span>
              ) : null}
              {response.citations.length > 0 ? (
                <span className="wo-pill wo-pill--emerald">
                  <CheckCircle2 className="size-3.5" />
                  {response.citations.length} citations
                </span>
              ) : null}
            </div>

            {response.requires_approval ? (
              <div className="wo-banner-amber" role="region" aria-label="Approval required">
                <AlertTriangle className="size-4 shrink-0" style={{ marginTop: 2 }} />
                <span style={{ fontSize: 12 }}>
                  <strong>Approval Required — execution paused.</strong>{" "}
                  {response.approval_reason ??
                    "This action requires human sign-off before execution."}
                </span>
              </div>
            ) : null}

            {response.routing_reason ? (
              <p className="wo-mono" style={{ margin: 0, color: "#71717a" }}>
                {response.routing_reason}
              </p>
            ) : null}

            <p className="wo-answer">{response.answer}</p>

            {response.citations.length > 0 ? (
              <div className="wo-citation-row">
                {response.citations.map((citation) => (
                  <span key={citation.chunk_id} className="wo-citation-chip">
                    <FileText className="size-3" />
                    {citation.document_title} · #{citation.chunk_index}
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </section>
    </div>
  );
}
