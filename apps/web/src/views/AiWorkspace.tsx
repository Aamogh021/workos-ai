import { useEffect, useRef, useState } from "react";

import {
  AlertTriangle,
  ArrowUp,
  CheckCircle2,
  FileText,
  Hourglass,
  Loader2,
  Route,
  Search,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  apiClient,
  type AgentChatResponse,
  type Citation,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const QUICK_PROMPTS: { label: string; prompt: string }[] = [
  {
    label: "Engineering",
    prompt:
      "Summarize Sev-1 incident runbooks and recent PagerDuty escalations for the payments service.",
  },
  {
    label: "Finance",
    prompt:
      "Audit Q4 SaaS vendor renewals exceeding $25k and list pending Finance Controller approvals.",
  },
  {
    label: "HR",
    prompt:
      "Draft Q1 promotion & compensation adjustment memo for L6+ engineering leads (requires approval).",
  },
  {
    label: "Company Brain",
    prompt:
      "Search Company Brain for our SOC2 Type II data retention policy and cite relevant chunks.",
  },
];

interface Turn {
  id: string;
  message: string;
  createdAt: string;
  pending: boolean;
  response: AgentChatResponse | null;
  error: string | null;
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

function citationMeta(citation: Citation): string {
  const parts: string[] = [];
  if (citation.page !== null) parts.push(`page ${citation.page}`);
  if (citation.section) parts.push(citation.section);
  if (citation.row !== null) parts.push(`row ${citation.row}`);
  return parts.join(" · ");
}

interface AiWorkspaceProps {
  identityEmail: string;
  focusTick: number;
  onCitationSelect: (citation: Citation) => void;
}

export default function AiWorkspace({
  identityEmail,
  focusTick,
  onCitationSelect,
}: AiWorkspaceProps) {
  const [prompt, setPrompt] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sending, setSending] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (focusTick > 0) {
      textareaRef.current?.focus();
    }
  }, [focusTick]);

  async function submitMessage(rawMessage: string) {
    const message = rawMessage.trim();
    if (!message || sending) {
      return;
    }
    const turnId =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `${Date.now()}`;
    const turn: Turn = {
      id: turnId,
      message,
      createdAt: new Date().toISOString(),
      pending: true,
      response: null,
      error: null,
    };
    setTurns((current) => [...current, turn]);
    setPrompt("");
    setSending(true);

    try {
      const response = await apiClient.chatAgent({ message, top_k: 5 });
      setTurns((current) =>
        current.map((item) =>
          item.id === turnId ? { ...item, pending: false, response } : item,
        ),
      );
    } catch (error) {
      const detail =
        error instanceof ApiError
          ? `${error.detail}${error.status > 0 ? ` (HTTP ${error.status})` : ""}`
          : "The agent request failed unexpectedly.";
      setTurns((current) =>
        current.map((item) =>
          item.id === turnId ? { ...item, pending: false, error: detail } : item,
        ),
      );
    } finally {
      setSending(false);
    }
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submitMessage(prompt);
  }

  function fillPrompt(text: string) {
    setPrompt(text);
    textareaRef.current?.focus();
  }

  return (
    <div className="flex min-h-full flex-col">
      <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-6 py-6">
        {turns.length === 0 ? (
          <section className="rounded-md border border-dashed border-border-strong bg-surface-canvas p-8 text-center">
            <Route className="mx-auto size-6 text-ink-muted" />
            <h2 className="mt-3 text-title-sm text-on-surface">New Query</h2>
            <p className="mx-auto mt-1 max-w-md text-body-sm text-ink-muted">
              Ask across Engineering, Finance, HR, or Company Brain. Requests
              are routed automatically and sensitive actions are flagged for
              human approval.
            </p>
          </section>
        ) : null}

        {turns.map((turn) => (
          <div key={turn.id} className="flex flex-col gap-4">
            <article className="rounded-md border border-border bg-surface-subtle p-4">
              <header className="flex items-center justify-between gap-4">
                <span className="text-label-md text-on-surface">
                  {identityEmail}
                </span>
                <span className="font-mono text-mono-sm tabular-nums text-on-surface-subtle">
                  {turn.createdAt}
                </span>
              </header>
              <p className="mt-2 text-body-md whitespace-pre-wrap text-on-surface">
                {turn.message}
              </p>
            </article>

            {turn.pending ? (
              <article className="flex items-center gap-3 rounded-md border border-border bg-surface p-6 text-body-sm text-ink-secondary">
                <Loader2 className="size-4 animate-spin text-primary" />
                Routing to a specialist agent…
              </article>
            ) : null}

            {turn.error ? (
              <article className="flex items-start gap-3 rounded-md border border-rose-border bg-rose-container p-4 text-on-rose-container">
                <AlertTriangle className="mt-0.5 size-5 shrink-0" />
                <div>
                  <h3 className="text-title-sm">Request Failed</h3>
                  <p className="text-body-sm">{turn.error}</p>
                </div>
              </article>
            ) : null}

            {turn.response ? (
              <article className="rounded-md border border-border bg-surface p-6">
                <header className="flex flex-col gap-2 border-b border-border pb-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-1.5 rounded border border-border bg-surface-canvas px-3 py-1 font-mono text-mono-sm text-on-surface">
                        <Route className="size-3.5 text-primary" />
                        @router -&gt; {agentLabel(turn.response.selected_agent)}
                      </span>
                      {turn.response.citations.length > 0 ? (
                        <Badge variant="emerald">
                          <CheckCircle2 />
                          Verified Source
                        </Badge>
                      ) : null}
                      {turn.response.requires_approval ? (
                        <Badge variant="amber">
                          <Hourglass />
                          Approval Required
                        </Badge>
                      ) : null}
                    </div>
                    <span className="font-mono text-mono-sm tabular-nums text-ink-muted">
                      {turn.response.citations.length} citations
                    </span>
                  </div>
                  {turn.response.routing_reason ? (
                    <p className="text-body-sm text-ink-muted">
                      Routing reason: {turn.response.routing_reason}
                    </p>
                  ) : null}
                </header>

                {turn.response.requires_approval ? (
                  <div
                    role="region"
                    aria-label="Human approval required banner"
                    className="mt-4 flex items-start gap-3 rounded-md border border-amber-border bg-amber-container px-4 py-3 text-on-amber-container"
                  >
                    <AlertTriangle className="mt-0.5 size-5 shrink-0" />
                    <div>
                      <h3 className="text-title-sm">
                        Approval Required — Execution Paused
                      </h3>
                      <p className="text-body-sm">
                        {turn.response.approval_reason ??
                          "This action requires human sign-off before execution."}{" "}
                        <span className="font-mono text-mono-sm">
                          requires_approval: true
                        </span>
                      </p>
                    </div>
                  </div>
                ) : null}

                <p className="mt-4 text-body-md leading-relaxed whitespace-pre-wrap text-on-surface">
                  {turn.response.answer}
                </p>

                {turn.response.citations.length > 0 ? (
                  <div className="mt-5 flex flex-col gap-2">
                    <h3 className="text-label-md text-ink-muted">
                      Retrieved Citations (Company Brain)
                    </h3>
                    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                      {turn.response.citations.map((citation) => (
                        <button
                          key={citation.chunk_id}
                          type="button"
                          onClick={() => onCitationSelect(citation)}
                          className="flex flex-col gap-3 rounded-md border border-border bg-surface-canvas p-4 text-left transition-colors duration-100 ease-out hover:border-primary"
                        >
                          <span className="flex items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-2 font-mono text-mono-sm text-ink-secondary tabular-nums">
                              <FileText className="size-4" />
                              {citation.document_id.slice(0, 8)}
                            </span>
                            <span className="font-mono text-mono-sm text-ink-muted tabular-nums">
                              chunk #{citation.chunk_index}
                            </span>
                          </span>
                          <span className="text-title-sm text-on-surface">
                            {citation.document_title}
                          </span>
                          {citationMeta(citation) ? (
                            <span className="font-mono text-mono-sm text-ink-muted">
                              {citationMeta(citation)}
                            </span>
                          ) : null}
                          <span className="text-label-md font-medium text-primary">
                            Inspect in Company Brain
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}
              </article>
            ) : null}
          </div>
        ))}
      </div>

      <div className="sticky bottom-0 border-t border-border bg-surface-canvas px-6 py-4">
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-label-sm text-ink-muted">Quick fill:</span>
            {QUICK_PROMPTS.map((sample) => (
              <button
                key={sample.label}
                type="button"
                onClick={() => fillPrompt(sample.prompt)}
                className="inline-flex items-center gap-1 rounded border border-border bg-surface px-3 py-1 text-label-md text-on-surface transition-colors duration-100 hover:bg-surface-subtle"
              >
                {sample.label}
              </button>
            ))}
          </div>

          <form
            onSubmit={handleSubmit}
            className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3 transition-colors duration-100 focus-within:border-primary"
          >
            <label htmlFor="workspace-prompt-input" className="sr-only">
              Ask WorkOS AI
            </label>
            <div className="flex items-start gap-3">
              <Search className="mt-2 size-4 shrink-0 text-ink-muted" />
              <textarea
                id="workspace-prompt-input"
                ref={textareaRef}
                rows={2}
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void submitMessage(prompt);
                  }
                }}
                placeholder="Ask WorkOS AI across Engineering, Finance, HR, or Company Brain..."
                className="w-full resize-none border-0 bg-transparent p-0 text-body-md text-on-surface placeholder:text-ink-muted focus:ring-0"
              />
            </div>
            <div className="flex items-center justify-between gap-4 border-t border-border pt-2">
              <span className="hidden font-mono text-mono-sm text-ink-muted sm:inline">
                Enter to send · Shift+Enter for newline
              </span>
              <Button
                type="submit"
                disabled={sending || !prompt.trim()}
                className={cn("ml-auto gap-1.5 bg-primary text-on-primary hover:bg-primary-hover")}
              >
                {sending ? (
                  <Loader2 className="animate-spin" />
                ) : (
                  <ArrowUp />
                )}
                Send Query
              </Button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
