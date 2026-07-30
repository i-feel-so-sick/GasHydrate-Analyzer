import { lazy } from "react";

// Keep this identity outside App.tsx so Fast Refresh of the app shell does not
// remount Plotly and allocate a fresh WebGL context.
export const LazyChartPanel = lazy(() =>
  import("./ChartPanel").then((module) => ({
    default: module.ChartPanel,
  })),
);
