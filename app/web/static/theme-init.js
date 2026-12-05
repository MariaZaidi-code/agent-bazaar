// Restore saved theme before first paint. Runs synchronously in <head>.
// External file (CSP style/script-src 'self' blocks inline scripts).
try {
  const saved = localStorage.getItem("agent-bazaar-theme");
  if (saved === "light" || saved === "dark" || saved === "high-contrast")
    document.documentElement.dataset.theme = saved;
} catch (error) {}
