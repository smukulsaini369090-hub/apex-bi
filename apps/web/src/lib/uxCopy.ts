/**
 * Centralized plain-language labels and 1-line tooltip copy for APEX BI.
 * Every technical badge, icon action, or diagnostic term maps here so
 * non-technical users understand every control within 3 seconds.
 */

export const UX_COPY = {
  tabs: {
    overview: {
      label: "Overview",
      tooltip: "Executive summary, key metrics, interactive charts, and active filters.",
    },
    data: {
      label: "Data & Health",
      tooltip: "Quality score, one-click cleaning switches, and searchable data table.",
    },
    predict: {
      label: "Predict & What-If",
      tooltip: "Future forecasts, unusual spike alerts, and scenario sliders.",
    },
    exports: {
      label: "Exports",
      tooltip: "Download a board-ready PDF report, PowerPoint deck, or cleaned data file.",
    },
  },

  header: {
    historyToggle: {
      label: "Open workspace history",
      tooltip: "Browse, search, rename, or delete saved local datasets.",
    },
    sheets: {
      label: "Switch Sheets",
      tooltip: "Analyze a different sheet or combine sheets from this Excel workbook.",
    },
    commandPalette: {
      label: "Quick Search",
      tooltip: "Jump to any tab, chart, export, or action (Ctrl+K).",
    },
    askAi: {
      label: "Ask AI",
      tooltip: "Ask plain-English questions about your data. Answers check real queries.",
    },
    uploadAnother: {
      label: "Upload Dataset",
      tooltip: "Add a new CSV, Excel, JSON, or Parquet file. Processed 100% locally.",
    },
    themeToLight: {
      label: "Switch to Porcelain Light mode",
      tooltip: "Switch to warm light mode for daylight reading and printing.",
    },
    themeToOled: {
      label: "Switch to Obsidian OLED mode",
      tooltip: "Switch to high-contrast dark mode for focused screen work.",
    },
    buildDashboard: {
      label: "Build Dashboard",
      tooltip: "Analyze your data and generate verified KPIs and charts automatically.",
    },
    regenerateDashboard: {
      label: "Rebuild",
      tooltip: "Re-run dashboard analysis using your latest cleaned data.",
    },
  },

  badges: {
    verifyMath: {
      label: "Verify Math & SQL",
      tooltip: "Inspect the exact database query, rows scanned, and runtime behind this number.",
    },
    numbersVerified: {
      label: "Numbers Verified",
      tooltip: "Every figure in this summary was checked against executed database queries.",
    },
    needsReview: {
      label: "Review Recommended",
      tooltip: "One or more statements could not be automatically matched to a query output.",
    },
    exactFormulaMode: {
      label: "Exact Formula Mode",
      tooltip: "Uses direct arithmetic relationships (e.g., Price × Quantity) for exact results.",
    },
    trendEstimateMode: {
      label: "Trend Estimate Mode",
      tooltip: "Uses historical statistical regression to estimate likely impact.",
    },
    dataQualityScore: {
      label: "Data Quality Score",
      tooltip: "Weighted 0–100 score across completeness, consistency, uniqueness, validity, and dates.",
    },
    forecastAccuracy: {
      label: "Forecast Accuracy",
      tooltip: "Estimated holdout accuracy (100% minus MAPE) on recent historical periods.",
    },
    pinToOverview: {
      label: "Pin to Overview",
      tooltip: "Keep this chart on your Overview tab synced with global filters.",
    },
  },

  onboarding: {
    headline: "Drop your data. Get verified answers.",
    subtitle:
      "Everything runs privately on your computer. Upload a spreadsheet or try a real sample dataset to clean, explore, predict, and export in seconds.",
    steps: [
      { step: "1", label: "Upload or pick a sample", detail: "CSV, Excel, JSON, or Parquet" },
      { step: "2", label: "Auto-clean & verify", detail: "Instant quality score & safe fixes" },
      { step: "3", label: "Explore, ask AI & export", detail: "Verified charts, forecasts & PDF" },
    ],
    samplesHeading: "Or try a real sample dataset in 1 click",
  },

  sheetPicker: {
    title: "Choose Excel Sheets to Analyze",
    subtitle: "Pick a single tab to focus on, or combine multiple tabs into one table.",
    singleLabel: "Analyze one sheet",
    singleHint: "Best when each tab is a separate report (for example, Sales vs. Grades).",
    mergeLabel: "Combine all sheets together",
    mergeHint: "Stacks selected sheets vertically and tracks which sheet each row came from.",
  },

  aiSetup: {
    statusConnected: "AI Ready",
    statusOffline: "Connect AI",
    statusConnectedTooltip: "AI provider is connected and ready for dashboards and Ask AI. Click to manage.",
    statusOfflineTooltip: "Running in Offline Analytics Mode. Click to connect Gemini or a local AI router.",
    optionalBannerTitle: "Step 0 (Optional): Connect AI in 30 seconds",
    optionalBannerSubtitle:
      "Unlock automatic dashboards and Ask AI Q&A, or keep using all local analytics offline.",
    dialogTitle: "AI Provider Setup",
    dialogDescription:
      "Connect Google Gemini or a local AI router with zero terminal editing. Keys stay strictly on this computer.",
    resumeBuildHint:
      "Connect a provider below and your dashboard will start building automatically.",
    resumeAskHint:
      "Connect a provider below and Ask AI will open right away.",
  },
} as const;

export function formatForecastAccuracy(mapePct: number | null | undefined): string {
  if (mapePct === null || mapePct === undefined || !Number.isFinite(mapePct)) {
    return "Accuracy: —";
  }
  const acc = Math.max(0, Math.min(100, 100 - mapePct));
  return `Forecast Accuracy: ${acc.toFixed(1)}%`;
}
