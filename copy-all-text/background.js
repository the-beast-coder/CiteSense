// When the toolbar button is clicked, inject a function into the current tab
chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.id) return;

  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        // Grab the page's visible text (roughly what's shown to users)
        const text = document.body ? document.body.innerText : "";

        // Fallback copy method that's reliable in content pages
        const ta = document.createElement("textarea");
        ta.value = text;
        // Avoid scrolling the page
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.focus();
        ta.select();

        let success = false;
        try {
          success = document.execCommand("copy");
        } catch (_) {
          success = false;
        } finally {
          ta.remove();
        }

        return { success, length: text.length };
      },
    });

    // Optional: give quick feedback via the badge text
    if (result && result.success) {
      chrome.action.setBadgeText({ tabId: tab.id, text: "OK" });
      setTimeout(() => chrome.action.setBadgeText({ tabId: tab.id, text: "" }), 1000);
    } else {
      chrome.action.setBadgeText({ tabId: tab.id, text: "ERR" });
      setTimeout(() => chrome.action.setBadgeText({ tabId: tab.id, text: "" }), 1500);
    }
  } catch (e) {
    // If the page is a restricted URL (e.g., Chrome Web Store), injection will fail
    chrome.action.setBadgeText({ tabId: tab.id, text: "ERR" });
    setTimeout(() => chrome.action.setBadgeText({ tabId: tab.id, text: "" }), 1500);
    console.error(e);
  }
});
