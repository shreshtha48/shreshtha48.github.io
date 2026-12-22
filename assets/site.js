// Light/dark toggle and the "copy feed address" button.
// The <head> applies a saved choice before the page paints; this file wires up the controls.
// The choice lives in data-color, not data-theme, so a page that embeds the site and sets data-theme can't undo it.
{
  const root = document.documentElement;
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const btn = document.getElementById("theme-toggle");
  const label = btn ? btn.querySelector(".label") : null;

  const mode = () => root.dataset.color || root.dataset.theme || (media.matches ? "dark" : "light");
  const show = () => {
    const m = mode();
    root.dataset.mode = m;
    if (btn) {
      btn.setAttribute("aria-pressed", m === "dark" ? "true" : "false");
      if (label) label.textContent = m === "dark" ? "Light mode" : "Dark mode";
      btn.title = m === "dark" ? "Switch to light mode" : "Switch to dark mode";
    }
  };

  if (btn) btn.addEventListener("click", () => {
    const next = mode() === "dark" ? "light" : "dark";
    root.dataset.color = next;
    try { localStorage.setItem("theme", next); } catch (e) {}
    show();
  });
  media.addEventListener("change", show);
  new MutationObserver(show).observe(root, { attributes: true, attributeFilter: ["data-theme", "data-color"] });
  show();

  for (const b of document.querySelectorAll("[data-copy]")) {
    b.addEventListener("click", async () => {
      const text = b.getAttribute("data-copy");
      try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; }
      catch (e) {
        const code = b.parentElement.querySelector("code");
        if (code) { const r = document.createRange(); r.selectNodeContents(code); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
        b.textContent = "Press Ctrl+C";
      }
      setTimeout(() => { b.textContent = "Copy"; }, 2000);
    });
  }
}
