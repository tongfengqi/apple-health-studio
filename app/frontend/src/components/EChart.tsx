import { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { EChartsOption } from "echarts";

interface EChartProps {
  option: EChartsOption | Record<string, any>;
  height?: number | string;
  theme?: "light" | "dark";
  onChartClick?: (params: any) => void;
}

function normalizeSeriesColors(option: Record<string, any>): EChartsOption {
  const baseText = {
    fontFamily: '"Plus Jakarta Sans", "PingFang SC", "Microsoft YaHei UI", sans-serif',
  };
  if (!option || !Array.isArray(option.series)) {
    return { textStyle: baseText, ...option } as EChartsOption;
  }
  const series = option.series.map((s: any) => {
    if (!s || typeof s !== "object") return s;
    const lineColor = s.lineStyle?.color;
    const itemColor = s.itemStyle?.color;
    if (lineColor && typeof lineColor === "string" && !itemColor) {
      return { ...s, itemStyle: { ...(s.itemStyle || {}), color: lineColor } };
    }
    if (itemColor && typeof itemColor === "string" && s.type === "line" && !lineColor) {
      return { ...s, lineStyle: { ...(s.lineStyle || {}), color: itemColor } };
    }
    return s;
  });
  return { textStyle: baseText, ...option, series } as EChartsOption;
}

export function EChart({ option, height = 300, theme = "light", onChartClick }: EChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);
  const clickRef = useRef(onChartClick);
  clickRef.current = onChartClick;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    instanceRef.current = chart;

    chart.on("click", (params) => {
      clickRef.current?.(params);
    });

    const ro = new ResizeObserver(() => {
      chart.resize();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.dispose();
      instanceRef.current = null;
    };
  }, [theme]);

  useEffect(() => {
    const chart = instanceRef.current;
    if (!chart) return;
    chart.setOption(normalizeSeriesColors(option), { notMerge: true, lazyUpdate: true });
  }, [option, theme]);

  return <div ref={containerRef} style={{ width: "100%", height }} />;
}

export function chartThemeColors(theme: "light" | "dark") {
  return theme === "dark"
    ? {
        axis: "#94a3b8",
        grid: "rgba(255,255,255,0.06)",
        pointer: "rgba(148,163,184,0.35)",
        tooltipBg: "rgba(15,23,42,0.95)",
        tooltipBorder: "rgba(255,255,255,0.12)",
        text: "#f1f5f9",
        muted: "#94a3b8",
        zoomBg: "rgba(255,255,255,0.04)",
        zoomFill: "rgba(45,212,191,0.16)",
        zoomHandle: "#2dd4bf",
      }
    : {
        axis: "#64748b",
        grid: "rgba(15,23,42,0.06)",
        pointer: "rgba(100,116,139,0.35)",
        tooltipBg: "rgba(255,255,255,0.97)",
        tooltipBorder: "rgba(15,23,42,0.09)",
        text: "#0f172a",
        muted: "#64748b",
        zoomBg: "rgba(15,23,42,0.035)",
        zoomFill: "rgba(13,148,136,0.13)",
        zoomHandle: "#0d9488",
      };
}

export function sleekTooltip(theme: "light" | "dark", extra?: Record<string, any>) {
  const c = chartThemeColors(theme);
  return {
    trigger: "axis",
    backgroundColor: c.tooltipBg,
    borderColor: c.tooltipBorder,
    borderWidth: 1,
    padding: [10, 13],
    textStyle: {
      color: c.text,
      fontSize: 12,
      fontFamily: '"Plus Jakarta Sans", "PingFang SC", "Microsoft YaHei UI", sans-serif',
    },
    axisPointer: {
      type: "line",
      lineStyle: { color: c.pointer, width: 1, type: "dashed" },
    },
    extraCssText: "border-radius:10px;box-shadow:0 10px 28px rgba(15,23,42,0.12);",
    ...extra,
  };
}

export function sleekDataZoom(theme: "light" | "dark", bottom = 6) {
  const c = chartThemeColors(theme);
  return [
    { type: "inside" },
    {
      type: "slider",
      height: 14,
      bottom,
      borderColor: "transparent",
      backgroundColor: c.zoomBg,
      fillerColor: c.zoomFill,
      showDetail: false,
      brushSelect: false,
      handleSize: "120%",
      handleStyle: { color: c.zoomHandle, borderWidth: 0 },
      moveHandleSize: 0,
      dataBackground: {
        lineStyle: { color: c.grid, width: 1 },
        areaStyle: { color: "transparent" },
      },
      selectedDataBackground: {
        lineStyle: { color: c.zoomHandle, width: 1 },
        areaStyle: { color: c.zoomFill },
      },
    },
  ];
}

export function fmtAxisDate(day: string, totalPoints: number): string {
  if (!day || day.length < 10) return day;
  if (totalPoints <= 100) return day.slice(5); // MM-DD
  return `${day.slice(2, 4)}/${day.slice(5, 7)}`; // YY/MM
}

export function fmtHoursHM(hrs: number | null | undefined): string {
  if (hrs == null || isNaN(hrs)) return "--";
  const mins = Math.round(hrs * 60);
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${h}h ${String(m).padStart(2, "0")}m`;
}

export function monoVal(text: string): string {
  return `<span style="font-family:'JetBrains Mono',monospace;font-weight:600;margin-left:12px;">${text}</span>`;
}
