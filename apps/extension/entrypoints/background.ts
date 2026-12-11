import { PENDING_SELECTION_PROMPT_KEY } from "../src/lib/page-context";

const MENU_ID = "workos-ask-about-selection";

/**
 * MV3 background service worker.
 *
 * Registers the "Ask WorkOS AI about selection" context menu on install,
 * stashes the selected text as a pending prompt in chrome.storage.local
 * on click, and opens the popup so the user can send/adjust it.
 */
export default defineBackground(() => {
  chrome.runtime.onInstalled.addListener(() => {
    chrome.contextMenus.create({
      id: MENU_ID,
      title: "Ask WorkOS AI about selection",
      contexts: ["selection"],
    });
  });

  chrome.contextMenus.onClicked.addListener(async (info) => {
    if (info.menuItemId !== MENU_ID) {
      return;
    }
    const selection = info.selectionText?.trim();
    if (!selection) {
      return;
    }

    try {
      await chrome.storage.local.set({
        [PENDING_SELECTION_PROMPT_KEY]: `Explain this selection:\n\n${selection}`,
      });
    } catch {
      return;
    }

    try {
      if (typeof chrome.action?.openPopup === "function") {
        await chrome.action.openPopup();
      }
    } catch {
      // Popup opening is best-effort; the pending prompt is also picked
      // up the next time the user opens the popup manually.
    }
  });
});
