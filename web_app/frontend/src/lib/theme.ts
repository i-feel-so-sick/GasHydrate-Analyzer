import { useEffect, useState, useCallback } from "react";

export type Theme = "light" | "dark";

const STORAGE_KEY = "thermoviz:theme";

function getInitialTheme(): Theme {
  if (typeof window === "undefined") return "dark";
  const stored = localStorage.getItem(STORAGE_KEY) as Theme | null;
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(getInitialTheme);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(STORAGE_KEY, theme);
  }, [theme]);

  const toggle = useCallback(() => {
    setTheme((t) => (t === "light" ? "dark" : "light"));
  }, []);

  return { theme, setTheme, toggle };
}

// ─── Plotly theme tokens ──────────────────────────────────────────

export type PlotlyTheme = {
  paper: string;
  plot: string;
  text: string;
  textMuted: string;
  grid: string;
  axis: string;
  legendBg: string;
  legendBorder: string;
  hoverBg: string;
  hoverBorder: string;
  hoverText: string;
  spike: string;
  palette: string[];
  emphasis: string;
  injectionLine: string;
  injectionMarker: string;
  injectionMarkerEdge: string;
  accumulationLine: string;
  accumulationFill: string;
  saturationLine: string;
  saturationFill: string;
  saturationRef: string;
};

export const plotlyThemes: Record<Theme, PlotlyTheme> = {
  light: {
    paper: "#ffffff",
    plot: "#ffffff",
    text: "#09090b",
    textMuted: "#52525b",
    grid: "#f4f4f5",
    axis: "#d4d4d8",
    legendBg: "rgba(255, 255, 255, 0.94)",
    legendBorder: "#e4e4e7",
    hoverBg: "#ffffff",
    hoverBorder: "#d4d4d8",
    hoverText: "#09090b",
    spike: "rgba(37, 99, 235, 0.4)",
    palette: [
      "#2563eb",
      "#10b981",
      "#f59e0b",
      "#ef4444",
      "#8b5cf6",
      "#06b6d4",
      "#ec4899",
      "#84cc16",
    ],
    emphasis: "#2563eb",
    injectionLine: "rgba(220, 38, 38, 0.45)",
    injectionMarker: "#dc2626",
    injectionMarkerEdge: "#7f1d1d",
    accumulationLine: "#2563eb",
    accumulationFill: "rgba(37, 99, 235, 0.1)",
    saturationLine: "#06b6d4",
    saturationFill: "rgba(6, 182, 212, 0.12)",
    saturationRef: "#10b981",
  },
  dark: {
    paper: "#0a0a0a",
    plot: "#0a0a0a",
    text: "#fafafa",
    textMuted: "#a1a1aa",
    grid: "#1f1f23",
    axis: "#3f3f46",
    legendBg: "rgba(17, 17, 17, 0.92)",
    legendBorder: "#27272a",
    hoverBg: "#18181b",
    hoverBorder: "#3f3f46",
    hoverText: "#fafafa",
    spike: "rgba(59, 130, 246, 0.45)",
    palette: [
      "#60a5fa",
      "#34d399",
      "#fbbf24",
      "#f87171",
      "#a78bfa",
      "#22d3ee",
      "#f472b6",
      "#a3e635",
    ],
    emphasis: "#60a5fa",
    injectionLine: "rgba(239, 68, 68, 0.5)",
    injectionMarker: "#ef4444",
    injectionMarkerEdge: "#7f1d1d",
    accumulationLine: "#60a5fa",
    accumulationFill: "rgba(96, 165, 250, 0.14)",
    saturationLine: "#22d3ee",
    saturationFill: "rgba(34, 211, 238, 0.14)",
    saturationRef: "#34d399",
  },
};
