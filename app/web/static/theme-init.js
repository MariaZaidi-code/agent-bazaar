try {
  const saved = localStorage.getItem("agent-bazaar-theme");
  if (saved === "light" || saved === "dark" || saved === "high-contrast")
    document.documentElement.dataset.theme = saved;
} catch (error) {}
