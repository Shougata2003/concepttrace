import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import "./index.css";

const initialTheme = (() => {
  try {
    const saved = window.localStorage.getItem("concepttrace_theme");
    if (saved === "light" || saved === "dark") {
      return saved;
    }
  } catch {
    // Ignore storage access errors.
  }
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
})();

document.documentElement.setAttribute("data-theme", initialTheme);

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <ErrorBoundary componentName="Root Application">
      <App />
    </ErrorBoundary>
  </StrictMode>
);
