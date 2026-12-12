// Live sprint page: every few seconds, fetch the live fragment and swap each [data-live] part,
// so a result saved by QA shows here without a page reload. Pauses while the tab is hidden,
// and does not replace a part the user is typing or clicking in.
(function () {
  const root = document.querySelector("[data-live-src]");
  if (!root) return;
  const src = root.dataset.liveSrc;
  async function refresh() {
    if (document.hidden) return;
    let html;
    try {
      const response = await fetch(src, { headers: { Accept: "text/html" }, cache: "no-store" });
      if (!response.ok) return;
      html = await response.text();
    } catch (err) {
      return; // network hiccup: keep the current view and try again on the next tick
    }
    const fresh = new DOMParser().parseFromString(html, "text/html");
    fresh.querySelectorAll("[data-live]").forEach(function (part) {
      const target = document.querySelector('[data-live="' + part.dataset.live + '"]');
      if (target && !target.contains(document.activeElement) && target.innerHTML !== part.innerHTML) {
        target.innerHTML = part.innerHTML;
      }
    });
  }
  setInterval(refresh, 4000);
  document.addEventListener("visibilitychange", refresh);
})();
