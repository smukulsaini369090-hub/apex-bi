(function () {
  try {
    var key = "apex-bi-theme";
    var saved = window.localStorage.getItem(key);
    var theme =
      saved === "light" || saved === "oled"
        ? saved
        : window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "oled"
          : "light";
    document.documentElement.dataset.theme = theme;
  } catch {
    document.documentElement.dataset.theme = "oled";
  }
})();
