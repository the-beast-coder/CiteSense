// Listen for messages from popup.js
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.action === "getPageContent") {
    sendResponse({
      html: document.documentElement.outerHTML
    });
  }
});
