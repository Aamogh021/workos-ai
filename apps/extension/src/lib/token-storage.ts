/**
 * Extension access-token storage.
 *
 * Prefers `chrome.storage.local` (the MV3-idiomatic store, shared with
 * the background worker) and falls back to `localStorage`/memory when
 * the extension APIs are unavailable (plain web/test environments).
 */
export interface TokenStorage {
  getToken(): Promise<string | null>;
  setToken(token: string): Promise<void>;
  clearToken(): Promise<void>;
}

const TOKEN_STORAGE_KEY = "workos_ai.access_token";

function hasChromeStorageLocal(): boolean {
  return (
    typeof chrome !== "undefined" &&
    typeof chrome.storage?.local?.get === "function"
  );
}

export class ExtensionTokenStorage implements TokenStorage {
  private memoryToken: string | null = null;

  async getToken(): Promise<string | null> {
    if (this.memoryToken) {
      return this.memoryToken;
    }
    if (hasChromeStorageLocal()) {
      try {
        const result = await chrome.storage.local.get(TOKEN_STORAGE_KEY);
        const value = result[TOKEN_STORAGE_KEY];
        if (typeof value === "string" && value) {
          this.memoryToken = value;
          return value;
        }
      } catch {
        // Fall through to localStorage/memory below.
      }
    }
    try {
      return window.localStorage.getItem(TOKEN_STORAGE_KEY) ?? this.memoryToken;
    } catch {
      return this.memoryToken;
    }
  }

  async setToken(token: string): Promise<void> {
    this.memoryToken = token;
    if (hasChromeStorageLocal()) {
      try {
        await chrome.storage.local.set({ [TOKEN_STORAGE_KEY]: token });
        return;
      } catch {
        // Fall through to localStorage below.
      }
    }
    try {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } catch {
      // In-memory copy above remains the fallback.
    }
  }

  async clearToken(): Promise<void> {
    this.memoryToken = null;
    if (hasChromeStorageLocal()) {
      try {
        await chrome.storage.local.remove(TOKEN_STORAGE_KEY);
      } catch {
        // Ignore and also clear the fallback store below.
      }
    }
    try {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    } catch {
      // Nothing persisted to remove.
    }
  }
}
