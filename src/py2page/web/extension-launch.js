// No tab inspection or page injection. The toolbar button opens our packaged UI.
chrome.action.onClicked.addListener(() => {
  chrome.tabs.create({ url: chrome.runtime.getURL("index.html") });
});
