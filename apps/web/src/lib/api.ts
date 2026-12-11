/**
 * Typed WorkOS AI API client.
 *
 * Reads the base URL from `VITE_API_BASE_URL` (default
 * `http://localhost:8000/api/v1`), attaches the stored bearer token when
 * present, and normalizes FastAPI error payloads into `ApiError`.
 */

import { BrowserTokenStorage, type TokenStorage } from "./token-storage";

export interface Identity {
  user_id: string | null;
  org_id: string | null;
  email: string | null;
  roles: string[];
}

export interface HealthStatus {
  status: string;
}

export interface DbHealthStatus {
  status: string;
  database: string;
}

export interface DevTokenRequest {
  email: string;
  roles: string[];
  org_id?: string | null;
  user_id?: string | null;
}

export interface DevTokenResponse {
  access_token: string;
  token_type: string;
  user_id: string;
  org_id: string;
  email: string;
  roles: string[];
}

export interface Citation {
  chunk_id: string;
  document_id: string;
  document_title: string;
  chunk_index: number;
  page: number | null;
  section: string | null;
  row: number | null;
}

export interface AgentChatRequest {
  message: string;
  top_k?: number;
}

export interface AgentChatResponse {
  answer: string;
  selected_agent: string | null;
  routing_reason: string;
  citations: Citation[];
  requires_approval: boolean;
  approval_reason: string | null;
  audit_events: string[];
}

export type DocumentVisibility = "private" | "org" | "restricted";

export interface DocumentItem {
  id: string;
  title: string;
  source_type: string;
  visibility: string;
  allowed_roles: string[] | null;
  status: string;
  created_at: string;
}

export interface IngestResponse extends DocumentItem {
  chunk_count: number;
}

export interface RagSearchRequest {
  query: string;
  top_k?: number;
}

export interface RetrievedChunk {
  chunk_id: string;
  document_id: string;
  document_title: string;
  chunk_index: number;
  content: string;
  metadata: Record<string, unknown>;
  dense_score: number | null;
  lexical_score: number | null;
  rrf_score: number;
}

export interface AuditLogItem {
  id: string;
  org_id: string;
  user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface ListAuditLogsParams {
  action?: string;
  limit?: number;
  offset?: number;
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function normalizeBaseUrl(raw: string | undefined): string {
  const value = raw?.trim() ? raw.trim() : "http://localhost:8000/api/v1";
  return value.replace(/\/+$/, "");
}

export const API_BASE_URL = normalizeBaseUrl(
  import.meta.env.VITE_API_BASE_URL as string | undefined,
);

function extractDetail(body: unknown, fallback: string): string {
  if (typeof body === "string" && body.trim()) {
    return body;
  }
  if (body !== null && typeof body === "object") {
    const detail = (body as { detail?: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => {
          if (item !== null && typeof item === "object") {
            const msg = (item as { msg?: unknown }).msg;
            return typeof msg === "string" ? msg : null;
          }
          return null;
        })
        .filter((msg): msg is string => msg !== null);
      if (messages.length > 0) {
        return messages.join("; ");
      }
    }
  }
  return fallback;
}

export class ApiClient {
  constructor(
    private readonly baseUrl: string,
    private readonly tokenStorage: TokenStorage,
  ) {}

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const headers = new Headers(init?.headers);
    const token = this.tokenStorage.getToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    if (
      init?.body !== undefined &&
      !(init.body instanceof FormData) &&
      !headers.has("Content-Type")
    ) {
      headers.set("Content-Type", "application/json");
    }

    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
    } catch {
      throw new ApiError(
        0,
        `Network error: could not reach the API at ${this.baseUrl}`,
      );
    }

    if (!response.ok) {
      let detail = response.statusText || `Request failed (${response.status})`;
      try {
        detail = extractDetail(await response.json(), detail);
      } catch {
        try {
          detail = extractDetail(await response.text(), detail);
        } catch {
          // Keep the status-text fallback.
        }
      }
      throw new ApiError(response.status, detail);
    }

    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  private postJson<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>(path, {
      method: "POST",
      body: JSON.stringify(body),
    });
  }

  getHealth(): Promise<HealthStatus> {
    return this.request<HealthStatus>("/health");
  }

  getDbHealth(): Promise<DbHealthStatus> {
    return this.request<DbHealthStatus>("/health/db");
  }

  getMe(): Promise<Identity> {
    return this.request<Identity>("/auth/me");
  }

  createDevToken(body: DevTokenRequest): Promise<DevTokenResponse> {
    return this.postJson<DevTokenResponse>("/auth/dev-token", body);
  }

  chatAgent(body: AgentChatRequest): Promise<AgentChatResponse> {
    return this.postJson<AgentChatResponse>("/agents/chat", body);
  }

  ingestDocument(args: {
    file: File;
    title: string;
    visibility: DocumentVisibility;
    allowedRoles: string[];
  }): Promise<IngestResponse> {
    const formData = new FormData();
    formData.append("file", args.file);
    if (args.title.trim()) {
      formData.append("title", args.title.trim());
    }
    formData.append("visibility", args.visibility);
    for (const role of args.allowedRoles) {
      if (role.trim()) {
        formData.append("allowed_roles", role.trim());
      }
    }
    return this.request<IngestResponse>("/documents/ingest", {
      method: "POST",
      body: formData,
    });
  }

  listDocuments(): Promise<DocumentItem[]> {
    return this.request<DocumentItem[]>("/documents");
  }

  searchRag(body: RagSearchRequest): Promise<RetrievedChunk[]> {
    return this.postJson<RetrievedChunk[]>("/rag/search", body);
  }

  listAuditLogs(params?: ListAuditLogsParams): Promise<AuditLogItem[]> {
    const searchParams = new URLSearchParams();
    if (params?.action) {
      searchParams.set("action", params.action);
    }
    if (params?.limit !== undefined) {
      searchParams.set("limit", String(params.limit));
    }
    if (params?.offset !== undefined) {
      searchParams.set("offset", String(params.offset));
    }
    const query = searchParams.toString();
    return this.request<AuditLogItem[]>(
      `/audit-logs${query ? `?${query}` : ""}`,
    );
  }
}

export const tokenStorage = new BrowserTokenStorage();
export const apiClient = new ApiClient(API_BASE_URL, tokenStorage);
