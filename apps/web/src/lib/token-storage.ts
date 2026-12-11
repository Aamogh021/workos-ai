/**
 * Access-token persistence abstraction.
 *
 * The API client only depends on this interface, so the browser
 * implementation can be swapped (e.g. extension storage) without
 * touching call sites.
 */
export interface TokenStorage {
  getToken(): string | null;
  setToken(token: string): void;
  clearToken(): void;
}

const TOKEN_STORAGE_KEY = "workos_ai.access_token";

/**
 * Browser `localStorage`-backed token storage, with an in-memory
 * fallback when Web Storage is unavailable (private mode, quota, SSR).
 */
export class BrowserTokenStorage implements TokenStorage {
  private memoryToken: string | null = null;

  getToken(): string | null {
    try {
      return window.localStorage.getItem(TOKEN_STORAGE_KEY) ?? this.memoryToken;
    } catch {
      return this.memoryToken;
    }
  }

  setToken(token: string): void {
    this.memoryToken = token;
    try {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } catch {
      // Fall back to the in-memory copy above.
    }
  }

  clearToken(): void {
    this.memoryToken = null;
    try {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    } catch {
      // Nothing persisted to remove.
    }
  }
}
