import { useCallback, useEffect, useRef, useState } from "react";

import {
  AlertTriangle,
  Brain,
  CheckCircle2,
  FileText,
  Loader2,
  Search,
  Upload,
  Zap,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  apiClient,
  type DocumentItem,
  type DocumentVisibility,
  type RetrievedChunk,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".txt", ".md", ".csv"];
const ROLE_OPTIONS = ["admin", "finance", "engineering", "hr", "member"];

const VISIBILITY_OPTIONS: { value: DocumentVisibility; label: string }[] = [
  { value: "org", label: "Org-Wide" },
  { value: "restricted", label: "Restricted" },
  { value: "private", label: "Private" },
];

function errorDetail(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return `${error.detail}${error.status > 0 ? ` (HTTP ${error.status})` : ""}`;
  }
  return fallback;
}

function formatScore(value: number | null): string {
  if (value === null) {
    return "—";
  }
  return value <= 1 ? value.toFixed(3) : value.toFixed(2);
}

function scorePercent(value: number | null): number {
  if (value === null) {
    return 0;
  }
  return Math.min(100, Math.max(0, value * 100));
}

function visibilityVariant(
  visibility: string,
): "emerald" | "amber" | "slate" {
  if (visibility === "org") return "emerald";
  if (visibility === "restricted") return "amber";
  return "slate";
}

function ScoreBar({
  label,
  value,
  barClassName,
}: {
  label: string;
  value: number | null;
  barClassName: string;
}) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between">
        <span className="text-label-sm text-ink-muted">{label}</span>
        <span className="font-mono text-mono-sm tabular-nums text-on-surface">
          {formatScore(value)}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-subtle">
        <div
          className={cn("h-full rounded-full", barClassName)}
          style={{ width: `${scorePercent(value)}%` }}
        />
      </div>
    </div>
  );
}

interface CompanyBrainProps {
  authEpoch: number;
  initialSearchQuery: string;
  searchNonce: number;
  onDocumentsCount: (count: number) => void;
}

export default function CompanyBrain({
  authEpoch,
  initialSearchQuery,
  searchNonce,
  onDocumentsCount,
}: CompanyBrainProps) {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [docsLoading, setDocsLoading] = useState(true);
  const [docsError, setDocsError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [visibility, setVisibility] = useState<DocumentVisibility>("org");
  const [selectedRoles, setSelectedRoles] = useState<string[]>([
    "admin",
    "finance",
  ]);
  const [uploading, setUploading] = useState(false);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<RetrievedChunk[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [hasSearched, setHasSearched] = useState(false);

  const fetchDocuments = useCallback(async () => {
    setDocsLoading(true);
    setDocsError(null);
    try {
      const items = await apiClient.listDocuments();
      setDocuments(items);
      onDocumentsCount(items.length);
    } catch (error) {
      setDocsError(errorDetail(error, "Failed to load documents."));
      onDocumentsCount(0);
    } finally {
      setDocsLoading(false);
    }
  }, [onDocumentsCount]);

  useEffect(() => {
    void fetchDocuments();
  }, [authEpoch, fetchDocuments]);

  const runSearch = useCallback(async (rawQuery: string) => {
    const query = rawQuery.trim();
    if (!query) {
      return;
    }
    setSearching(true);
    setSearchError(null);
    setHasSearched(true);
    try {
      const results = await apiClient.searchRag({ query, top_k: 5 });
      setSearchResults(results);
    } catch (error) {
      setSearchResults([]);
      setSearchError(errorDetail(error, "Hybrid search failed."));
    } finally {
      setSearching(false);
    }
  }, []);

  useEffect(() => {
    if (searchNonce > 0 && initialSearchQuery.trim()) {
      setSearchQuery(initialSearchQuery);
      void runSearch(initialSearchQuery);
    }
  }, [initialSearchQuery, runSearch, searchNonce]);

  function acceptFile(file: File | null | undefined) {
    setUploadError(null);
    setUploadMessage(null);
    if (!file) {
      return;
    }
    const lowerName = file.name.toLowerCase();
    const supported = ACCEPTED_EXTENSIONS.some((ext) =>
      lowerName.endsWith(ext),
    );
    if (!supported) {
      setUploadError(
        `Unsupported file type. Accepted: ${ACCEPTED_EXTENSIONS.join(", ")}.`,
      );
      return;
    }
    setSelectedFile(file);
    if (!title.trim()) {
      setTitle(file.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " "));
    }
  }

  function toggleRole(role: string) {
    setSelectedRoles((current) =>
      current.includes(role)
        ? current.filter((item) => item !== role)
        : [...current, role],
    );
  }

  async function handleUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile || uploading) {
      return;
    }
    setUploading(true);
    setUploadError(null);
    setUploadMessage(null);
    try {
      const result = await apiClient.ingestDocument({
        file: selectedFile,
        title,
        visibility,
        allowedRoles: selectedRoles,
      });
      setUploadMessage(
        `Indexed "${result.title}" · ${result.chunk_count} chunks · ${result.status}`,
      );
      setSelectedFile(null);
      setTitle("");
      await fetchDocuments();
    } catch (error) {
      setUploadError(errorDetail(error, "Document upload failed."));
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="mx-auto grid w-full max-w-6xl grid-cols-1 items-start gap-6 px-6 py-6 lg:grid-cols-12">
      <div className="flex flex-col gap-6 lg:col-span-7">
        <section className="rounded-md border border-border bg-surface p-6">
          <header className="flex items-center justify-between gap-4 border-b border-border pb-4">
            <div>
              <h2 className="text-headline-md text-on-surface">
                Ingest &amp; Index Document
              </h2>
              <p className="text-body-sm text-ink-muted">
                Chunked and embedded locally with RBAC enforcement on every
                read.
              </p>
            </div>
            <span className="hidden font-mono text-mono-sm text-ink-muted sm:inline">
              BGE-small-en-v1.5 · 384d
            </span>
          </header>

          <form onSubmit={handleUpload} className="mt-4 flex flex-col gap-4">
            <input
              ref={fileInputRef}
              type="file"
              accept={ACCEPTED_EXTENSIONS.join(",")}
              className="hidden"
              onChange={(event) => acceptFile(event.target.files?.[0])}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(event) => {
                event.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragActive(false);
                acceptFile(event.dataTransfer.files?.[0]);
              }}
              className={cn(
                "flex flex-col items-center justify-center gap-2 rounded-md border border-dashed bg-surface-canvas p-6 text-center transition-colors duration-100",
                dragActive
                  ? "border-primary"
                  : "border-border-strong hover:border-primary",
              )}
            >
              <span className="flex size-9 items-center justify-center rounded border border-border bg-surface text-ink-secondary">
                <Upload className="size-5" />
              </span>
              <span className="text-label-lg text-on-surface">
                {selectedFile
                  ? selectedFile.name
                  : "Drop document here or browse workspace files"}
              </span>
              <span className="font-mono text-mono-sm text-ink-muted">
                PDF, DOCX, TXT, MD, CSV
                {selectedFile ? ` · ${(selectedFile.size / 1024).toFixed(1)} KB` : ""}
              </span>
            </button>

            <div className="flex flex-col gap-1">
              <label htmlFor="doc-title-input" className="text-label-md text-on-surface">
                Document Title
              </label>
              <input
                id="doc-title-input"
                type="text"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Defaults to the file name"
                className="w-full rounded border border-border bg-surface px-3 py-2 text-body-sm text-on-surface focus:border-primary focus:ring-0"
              />
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="flex flex-col gap-1">
                <span className="text-label-md text-on-surface">
                  Visibility Scope
                </span>
                <div
                  className="grid grid-cols-3 rounded border border-border bg-surface-subtle p-1"
                  role="group"
                  aria-label="Visibility scope"
                >
                  {VISIBILITY_OPTIONS.map((option) => (
                    <button
                      key={option.value}
                      type="button"
                      onClick={() => setVisibility(option.value)}
                      className={cn(
                        "rounded-sm px-2 py-1 text-label-sm transition-colors duration-100",
                        visibility === option.value
                          ? "border border-border bg-surface font-semibold text-on-surface"
                          : "text-on-surface-subtle hover:text-on-surface",
                      )}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex flex-col gap-1">
                <span className="text-label-md text-on-surface">
                  Authorized Roles
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {ROLE_OPTIONS.map((role) => {
                    const active = selectedRoles.includes(role);
                    return (
                      <button
                        key={role}
                        type="button"
                        aria-pressed={active}
                        onClick={() => toggleRole(role)}
                        className={cn(
                          "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-mono-sm transition-colors duration-100",
                          active
                            ? "border-border bg-primary-container text-on-primary-container"
                            : "border-border bg-surface-subtle text-on-surface-subtle hover:text-on-surface",
                        )}
                      >
                        {active ? (
                          <span className="size-1.5 rounded-full bg-primary" />
                        ) : null}
                        {role}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            {uploadMessage ? (
              <p className="flex items-center gap-2 rounded border border-emerald-border bg-emerald-container px-3 py-2 text-body-sm text-on-emerald-container">
                <CheckCircle2 className="size-4 shrink-0" />
                {uploadMessage}
              </p>
            ) : null}
            {uploadError ? (
              <p className="flex items-center gap-2 rounded border border-rose-border bg-rose-container px-3 py-2 text-body-sm text-on-rose-container">
                <AlertTriangle className="size-4 shrink-0" />
                {uploadError}
              </p>
            ) : null}

            <footer className="flex items-center justify-between border-t border-border pt-3">
              <span className="hidden font-mono text-mono-sm text-ink-muted sm:inline">
                ACL: {selectedRoles.join(", ") || "(uploader only)"}
              </span>
              <Button
                type="submit"
                disabled={!selectedFile || uploading}
                className="gap-1.5 bg-primary text-on-primary hover:bg-primary-hover"
              >
                {uploading ? <Loader2 className="animate-spin" /> : <Zap />}
                Upload &amp; Index
              </Button>
            </footer>
          </form>
        </section>

        <section className="overflow-hidden rounded-md border border-border bg-surface">
          <header className="flex items-center justify-between gap-4 border-b border-border px-6 py-4">
            <div>
              <h2 className="text-headline-md text-on-surface">
                Authorized Knowledge Base
              </h2>
              <p className="text-body-sm text-ink-muted">
                Documents visible under your active role scope.
              </p>
            </div>
            <span className="font-mono text-mono-sm tabular-nums text-ink-muted">
              {docsLoading ? "loading…" : `${documents.length} documents`}
            </span>
          </header>

          {docsError ? (
            <p className="m-4 flex items-center gap-2 rounded border border-rose-border bg-rose-container px-3 py-2 text-body-sm text-on-rose-container">
              <AlertTriangle className="size-4 shrink-0" />
              {docsError}
            </p>
          ) : null}

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-border bg-surface-canvas">
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Doc ID</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Title</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Visibility</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Allowed Roles</th>
                  <th className="px-4 py-2 text-label-sm text-ink-muted">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {docsLoading ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-6 text-center text-body-sm text-ink-muted">
                      <Loader2 className="mr-2 inline size-4 animate-spin" />
                      Loading documents…
                    </td>
                  </tr>
                ) : documents.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-6 text-center text-body-sm text-ink-muted">
                      No documents are visible to the active role yet. Upload
                      one above.
                    </td>
                  </tr>
                ) : (
                  documents.map((document) => (
                    <tr
                      key={document.id}
                      className="transition-colors duration-100 hover:bg-surface-canvas"
                    >
                      <td className="px-4 py-3 font-mono text-mono-sm whitespace-nowrap tabular-nums text-ink-secondary">
                        {document.id.slice(0, 8)}
                      </td>
                      <td className="px-4 py-3">
                        <p className="text-label-lg text-on-surface">
                          {document.title}
                        </p>
                        <p className="font-mono text-mono-sm uppercase text-ink-muted">
                          {document.source_type}
                        </p>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={visibilityVariant(document.visibility)}>
                          {document.visibility}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-mono-sm text-ink-secondary">
                        {document.allowed_roles?.join(", ") || "—"}
                      </td>
                      <td className="px-4 py-3">
                        <Badge
                          variant={
                            document.status === "ready" ? "emerald" : "slate"
                          }
                        >
                          {document.status === "ready" ? "Indexed" : document.status}
                        </Badge>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <aside className="flex flex-col gap-4 rounded-md border border-border bg-surface p-6 lg:col-span-5">
        <header className="flex flex-col gap-1 border-b border-border pb-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-headline-md text-on-surface">
              <Brain className="size-4 text-primary" />
              Hybrid Search Inspector
            </h2>
            <span className="font-mono text-mono-sm text-primary">RRF k=60</span>
          </div>
          <p className="text-body-sm text-ink-muted">
            Reciprocal Rank Fusion of dense cosine similarity and lexical
            matching over your authorized documents.
          </p>
        </header>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            void runSearch(searchQuery);
          }}
          className="flex items-center gap-2 rounded border border-border bg-surface-canvas px-3 py-2 focus-within:border-primary"
        >
          <Search className="size-4 shrink-0 text-ink-muted" />
          <label htmlFor="hybrid-search-input" className="sr-only">
            Test hybrid search query
          </label>
          <input
            id="hybrid-search-input"
            type="text"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="cloud reserve dual sign-off $50k"
            className="w-full border-0 bg-transparent p-0 font-mono text-mono-sm text-on-surface focus:ring-0"
          />
          <Button
            type="submit"
            disabled={searching || !searchQuery.trim()}
            className="shrink-0 bg-primary text-on-primary hover:bg-primary-hover"
          >
            {searching ? <Loader2 className="animate-spin" /> : null}
            Search
          </Button>
        </form>

        {searchError ? (
          <p className="flex items-center gap-2 rounded border border-rose-border bg-rose-container px-3 py-2 text-body-sm text-on-rose-container">
            <AlertTriangle className="size-4 shrink-0" />
            {searchError}
          </p>
        ) : null}

        {searching ? (
          <p className="flex items-center gap-2 text-body-sm text-ink-muted">
            <Loader2 className="size-4 animate-spin" /> Ranking hybrid
            candidates…
          </p>
        ) : hasSearched && searchResults.length === 0 && !searchError ? (
          <p className="rounded border border-dashed border-border-strong bg-surface-canvas p-4 text-center text-body-sm text-ink-muted">
            No chunks matched under your current role scope.
          </p>
        ) : null}

        <div className="flex flex-col gap-4">
          {searchResults.map((chunk, index) => (
            <article
              key={chunk.chunk_id}
              className="flex flex-col gap-3 rounded-md border border-border bg-surface-canvas p-4"
            >
              <header className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 font-mono text-mono-sm tabular-nums text-ink-secondary">
                  <FileText className="size-4" />#{index + 1}{" "}
                  {chunk.document_title} · chunk #{chunk.chunk_index}
                </span>
                <span className="rounded border border-border bg-primary-container px-2 py-0.5 font-mono text-mono-sm tabular-nums text-on-primary-container">
                  rrf: {chunk.rrf_score.toFixed(3)}
                </span>
              </header>
              <p className="text-body-sm leading-relaxed text-ink-secondary">
                “{chunk.content}”
              </p>
              <div className="flex flex-col gap-2 border-t border-border pt-3">
                <ScoreBar
                  label="Dense (Cosine)"
                  value={chunk.dense_score}
                  barClassName="bg-primary"
                />
                <ScoreBar
                  label="Lexical (BM25)"
                  value={chunk.lexical_score}
                  barClassName="bg-emerald"
                />
              </div>
            </article>
          ))}
        </div>
      </aside>
    </div>
  );
}
