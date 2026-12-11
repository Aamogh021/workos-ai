/**
 * Active-tab page context extraction.
 *
 * Uses `chrome.tabs.query` + `chrome.scripting.executeScript` on a user
 * action (popup open, context-menu click, Save click). The `activeTab`
 * permission grants temporary access to the current tab for those
 * actions without requesting broad host permissions. Extracted text is
 * capped at 12,000 characters per field. Restricted pages (e.g.
 * `chrome://`) cannot be scripted; the tab's URL/title are returned as
 * a graceful fallback.
 */
export interface PageContext {
  url: string;
  title: string;
  selection: string;
  textContent: string;
}

export const MAX_PAGE_CONTEXT_CHARS = 12_000;

/** Storage key the context menu uses to hand a prompt to the popup. */
export const PENDING_SELECTION_PROMPT_KEY = "workos_ai.pending_selection_prompt";

interface InjectedPageData {
  url: string;
  title: string;
  selection: string;
  textContent: string;
}

function extractPageData(): InjectedPageData {
  // This function is serialized into the page by chrome.scripting; it
  // must be fully self-contained (no imports or closure variables).
  const maxChars = 12000;
  const selection = window.getSelection()?.toString() ?? "";
  const textContent = document.body?.innerText ?? "";
  return {
    url: window.location.href,
    title: document.title,
    selection: selection.slice(0, maxChars),
    textContent: textContent.slice(0, maxChars),
  };
}

function asPageContext(
  value: unknown,
  fallback: Pick<PageContext, "url" | "title">,
): PageContext | null {
  if (value === null || typeof value !== "object") {
    return null;
  }
  const record = value as Record<string, unknown>;
  const url = typeof record.url === "string" ? record.url : fallback.url;
  const title = typeof record.title === "string" ? record.title : fallback.title;
  const selection =
    typeof record.selection === "string"
      ? record.selection.slice(0, MAX_PAGE_CONTEXT_CHARS)
      : "";
  const textContent =
    typeof record.textContent === "string"
      ? record.textContent.slice(0, MAX_PAGE_CONTEXT_CHARS)
      : "";
  return { url, title, selection, textContent };
}

export async function getActiveTabPageContext(): Promise<PageContext | null> {
  if (typeof chrome === "undefined" || !chrome.tabs?.query) {
    return null;
  }

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const fallback: Pick<PageContext, "url" | "title"> = {
    url: tab?.url ?? "",
    title: tab?.title ?? "",
  };
  if (tab?.id === undefined) {
    return { ...fallback, selection: "", textContent: "" };
  }

  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractPageData,
    });
    const extracted = asPageContext(results[0]?.result, fallback);
    return (
      extracted ?? { ...fallback, selection: "", textContent: "" }
    );
  } catch {
    // Restricted pages (chrome://, Web Store, ...) reject scripting.
    return { ...fallback, selection: "", textContent: "" };
  }
}

export function pageDomain(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

export function buildAttachedContextMessage(
  userRequest: string,
  context: PageContext,
): string {
  const body = context.selection.trim()
    ? `Selected text:\n${context.selection.trim()}`
    : context.textContent.trim().slice(0, 6000);
  return [
    `Current page: ${context.title || "(untitled)"} (${context.url})`,
    body ? `Page context:\n${body}` : "",
    `User request:\n${userRequest}`,
  ]
    .filter(Boolean)
    .join("\n\n");
}
