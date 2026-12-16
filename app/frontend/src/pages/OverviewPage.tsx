import { useEffect, useMemo, useState } from "react";
import { Activity, AlertTriangle, Flame, Footprints, HeartPulse, Moon, Scale, Wind } from "lucide-react";
import { api } from "../api/client";
import {
  chartThemeColors,
  EChart,
  fmtAxisDate,
  monoVal,
  sleekDataZoom,
  sleekTooltip,
} from "../components/EChart";
import { InfoTip } from "../components/InfoTip";
import { MetricCard } from "../components/MetricCard";
import type { NavTab, RangeKey } from "../types/health";

interface OverviewPageProps {
  range: RangeKey;
  theme: "light" | "dark";
  onNavigate: (tab: NavTab) => void;
}

export function OverviewPage({ range, theme, onNavigate }: OverviewPageProps) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [activeMetrics, setActiveMetrics] = useState<{
    weight: boolean;
    sleep: boolean;
    stress: boolean;
    kcal: boolean;
  }>({ weight: true, sleep: false, stress: true, kcal: false });

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .overview(range)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [range]);

  const timelineOption = useMemo(() => {
    if (!data?.timeline) return {};
    const c = chartThemeColors(theme);
    const tl = data.timeline as any[];
    const days = tl.map((d) => d.day);

    const series: any[] = [];
    if (activeMetrics.weight) {
      series.push({
        name: "体重 EMA7",
        type: "line",
        yAxisIndex: 0,
        smooth: 0.35,
        showSymbol: false,
        symbolSize: 6,
        connectNulls: true,
        lineStyle: { width: 2.8, color: "#0d9488" },
        itemStyle: { color: "#0d9488" },
        areaStyle: {
          color: {
            type: "linear",
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: "rgba(13,148,136,0.16)" },
              { offset: 1, color: "rgba(13,148,136,0.0)" },
            ],
          },
        },
        data: tl.map((d) => d.weight_ema7),
      });
    }
    if (activeMetrics.sleep) {
      series.push({
        name: "睡眠评分",
        type: "line",
        yAxisIndex: 1,
        smooth: 0.3,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.7, color: "#2563eb", opacity: 0.85 },
        itemStyle: { color: "#2563eb" },
        data: tl.map((d) => d.sleep_score),
      });
    }
    if (activeMetrics.stress) {
      series.push({
        name: "压力指数",
        type: "line",
        yAxisIndex: 1,
        smooth: 0.3,
        showSymbol: false,
        connectNulls: true,
        lineStyle: { width: 1.7, color: "#e11d48", opacity: 0.85 },
        itemStyle: { color: "#e11d48" },
        markLine: {
          silent: true,
          symbol: "none",
          data: [
            {
              yAxis: 65,
              label: { formatter: "高压线 65", position: "insideEndTop", color: "rgba(225,29,72,0.7)", fontSize: 10 },
              lineStyle: { type: "dashed", color: "rgba(225,29,72,0.35)", width: 1 },
            },
          ],
        },
        data: tl.map((d) => d.stress_score),
      });
    }
    if (activeMetrics.kcal) {
      series.push({
        name: "活动热量",
        type: "bar",
        yAxisIndex: 2,
        barMaxWidth: 8,
        itemStyle: { color: "rgba(217,119,6,0.32)", borderRadius: [3, 3, 0, 0] },
        data: tl.map((d) => d.active_kcal),
      });
    }

    return {
      tooltip: sleekTooltip(theme, {
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const idx = params[0].dataIndex;
          const row = tl[idx];
          const lines = [`<div style="font-weight:700;margin-bottom:6px;font-family:'JetBrains Mono',monospace;">${row.day}</div>`];
          for (const p of params) {
            if (p.value == null) continue;
            const unit = p.seriesName.includes("体重") ? " kg" : p.seriesName.includes("热量") ? " kcal" : " 分";
            lines.push(
              `<div style="display:flex;justify-content:space-between;align-items:center;gap:14px;line-height:1.7;">
                <span>${p.marker}${p.seriesName}</span>${monoVal(`${Number(p.value).toFixed(p.seriesName.includes("热量") ? 0 : 1)}${unit}`)}
              </div>`
            );
          }
          return lines.join("");
        },
      }),
      legend: { top: 2, itemWidth: 14, itemHeight: 8, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 46, right: activeMetrics.kcal ? 88 : 46, top: 44, bottom: 44 },
      dataZoom: sleekDataZoom(theme),
      xAxis: {
        type: "category",
        data: days,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 11, formatter: (v: string) => fmtAxisDate(v, days.length) },
      },
      yAxis: [
        {
          type: "value",
          name: "kg",
          scale: true,
          axisLine: { show: false },
          axisTick: { show: false },
          nameTextStyle: { color: "#0d9488", fontSize: 11 },
          axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { lineStyle: { type: "dashed", color: c.grid } },
        },
        {
          type: "value",
          name: "评分/压力",
          min: 0,
          max: 100,
          axisLine: { show: false },
          axisTick: { show: false },
          nameTextStyle: { color: c.axis, fontSize: 11 },
          axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { show: false },
        },
        {
          type: "value",
          name: "kcal",
          show: activeMetrics.kcal,
          position: "right",
          offset: 46,
          axisLine: { show: false },
          axisTick: { show: false },
          nameTextStyle: { color: "#d97706", fontSize: 11 },
          axisLabel: { color: "#d97706", fontSize: 10.5, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { show: false },
        },
      ],
      series,
    };
  }, [data, theme, activeMetrics]);

  if (loading && !data) return <div className="card">正在加载...</div>;
  if (!data) return null;

  const body = data.pillars.body;
  const sleep = data.pillars.sleep;
  const stress = data.pillars.stress;
  const vitals = data.vitals || {};
  const bLatest = body.latest;
  const bFirst = body.first_in_range;
  const dw =
    bLatest && bFirst
      ? (bLatest.weight_ema7 ?? bLatest.weight_kg) - (bFirst.weight_ema7 ?? bFirst.weight_kg)
      : null;

  const sLatest = stress.latest;
  const slLatest = sleep.latest;

  const highHrDays = Array.from(
    new Set(
      (data.events || [])
        .filter((e: any) => e.event_type === "HighHeartRateEvent")
        .map((e: any) => e.day)
    )
  ) as string[];
  const lowCardioDays = Array.from(
    new Set(
      (data.events || [])
        .filter((e: any) => e.event_type === "LowCardioFitnessEvent")
        .map((e: any) => e.day)
    )
  ) as string[];

  return (
    <>
      {/* Row 1: 3 Primary Pillars */}
      <div className="grid-3">
        <div onClick={() => onNavigate("body")} style={{ cursor: "pointer" }}>
          <MetricCard
            icon={<Scale size={15} color="var(--accent-body)" />}
            label={`体重 · ${bLatest?.day ?? "--"}`}
            accentColor="var(--accent-body)"
            value={bLatest ? bLatest.weight_kg.toFixed(2) : "--"}
            unit="kg"
            badge={dw !== null ? `${dw >= 0 ? "+" : ""}${dw.toFixed(2)} kg` : undefined}
            badgeTone={dw !== null && dw < 0 ? "emerald" : "neutral"}
            footerLeft={`体脂 ${bLatest?.body_fat_pct ?? "--"}% · 去脂 ${bLatest?.lean_mass_kg ?? "--"} kg`}
            footerRight={`EMA7 ${bLatest?.weight_ema7 ?? "--"}`}
          />
        </div>

        <div onClick={() => onNavigate("sleep")} style={{ cursor: "pointer" }}>
          <MetricCard
            icon={<Moon size={15} color="var(--accent-sleep)" />}
            label={`睡眠 · 截至 ${slLatest?.day ?? "--"}`}
            accentColor="var(--accent-sleep)"
            value={sleep.avg_hours ? sleep.avg_hours.toFixed(2) : "--"}
            unit="h"
            badge={`均分 ${sleep.avg_score?.toFixed(0) ?? "--"}`}
            badgeTone={sleep.avg_score >= 78 ? "blue" : "amber"}
            footerLeft={`最近 ${slLatest?.day?.slice(5) ?? "--"} · ${slLatest ? (slLatest.total_sleep_min / 60).toFixed(2) : "--"}h`}
            footerRight={`效率 ${sleep.avg_efficiency?.toFixed(1) ?? "--"}%`}
          />
        </div>

        <div onClick={() => onNavigate("stress")} style={{ cursor: "pointer" }}>
          <MetricCard
            icon={<Activity size={15} color="var(--accent-stress)" />}
            label={`压力指数 · ${sLatest?.day ?? "--"}`}
            accentColor="var(--accent-stress)"
            value={sLatest ? sLatest.stress_score.toFixed(1) : "--"}
            unit="/ 100"
            badge={sLatest?.stress_level || "--"}
            badgeTone={
              sLatest?.stress_score >= 70
                ? "rose"
                : sLatest?.stress_score >= 55
                ? "amber"
                : "emerald"
            }
            footerLeft={`HRV ${stress.recent_7d_hrv ?? "--"} ms · RHR ${stress.recent_7d_rhr ?? "--"}`}
            footerRight={`均值 ${stress.avg_score?.toFixed(1) ?? "--"}`}
          />
        </div>
      </div>

      {/* Row 2: Secondary Vitals (Steps, SpO2, Walking HR, VO2Max) */}
      <div className="grid-4">
        <div onClick={() => onNavigate("radar")} style={{ cursor: "pointer" }}>
          <MetricCard
            icon={<Footprints size={14} color="var(--accent-amber)" />}
            label="日均步数"
            value={vitals.avg_steps != null ? Number(vitals.avg_steps).toLocaleString() : "--"}
            unit="步"
            badge={vitals.pct_under_5k != null ? `${vitals.pct_under_5k}% <5k` : undefined}
            badgeTone={vitals.pct_under_5k > 50 ? "amber" : "emerald"}
            footerLeft={`站立 ${vitals.avg_stand_hours ?? "--"} h`}
            footerRight="去重均值"
          />
        </div>

        <div onClick={() => onNavigate("radar")} style={{ cursor: "pointer" }}>
          <MetricCard
            icon={<Wind size={14} color="var(--accent-sleep)" />}
            label="平均血氧"
            value={vitals.avg_spo2 != null ? vitals.avg_spo2.toFixed(2) : "--"}
            unit="%"
            badge={`<90% · ${vitals.spo2_under_90 ?? 0}次`}
            badgeTone={(vitals.spo2_under_90 ?? 0) > 10 ? "amber" : "blue"}
            footerLeft="SpO₂"
            footerRight="点击排查"
          />
        </div>

        <div onClick={() => onNavigate("radar")} style={{ cursor: "pointer" }}>
          <MetricCard
            icon={<HeartPulse size={14} color="var(--accent-body)" />}
            label="步行心率"
            value={vitals.recent_walking_hr ?? "--"}
            unit="bpm"
            badge={
              vitals.delta_walking_hr != null
                ? `${vitals.delta_walking_hr >= 0 ? "+" : ""}${vitals.delta_walking_hr}`
                : undefined
            }
            badgeTone={vitals.delta_walking_hr != null && vitals.delta_walking_hr < 0 ? "emerald" : "neutral"}
            footerLeft="近 30 天均值"
            footerRight="心脏负担"
          />
        </div>

        <div onClick={() => onNavigate("fitness")} style={{ cursor: "pointer" }}>
          <MetricCard
            icon={<Flame size={14} color="var(--accent-emerald)" />}
            label="最大摄氧量"
            value={vitals.latest_vo2max ?? "--"}
            unit="VO₂"
            badge={`噪音 ${data.audio_events_count ?? 0}`}
            badgeTone="teal"
            footerLeft={`高压天数 ${stress.high_stress_days ?? 0}d`}
            footerRight={`熬夜 ${vitals.late_sleep_pct ?? "--"}%`}
          />
        </div>
      </div>

      {/* Row 3: Multi-Metric Synchronized Timeline */}
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            多维趋势
            <InfoTip text="支持滚轮缩放，可自由叠加体重均线、睡眠评分、压力指数与活动热量。" />
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {[
              { key: "weight", label: "体重 EMA7" },
              { key: "sleep", label: "睡眠评分" },
              { key: "stress", label: "压力指数" },
              { key: "kcal", label: "活动热量" },
            ].map((item) => {
              const on = activeMetrics[item.key as keyof typeof activeMetrics];
              return (
                <button
                  key={item.key}
                  className={`tag-chip ${on ? "active" : ""}`}
                  onClick={() =>
                    setActiveMetrics((prev) => ({
                      ...prev,
                      [item.key]: !prev[item.key as keyof typeof activeMetrics],
                    }))
                  }
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>
        <EChart option={timelineOption} height={320} theme={theme} />
      </div>

      {/* Row 4: Compact Status Strip (Zero long paragraphs) */}
      <div className="card" style={{ padding: "14px 18px" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
            <span style={{ fontSize: 13, fontWeight: 700, display: "inline-flex", alignItems: "center", gap: 6 }}>
              <AlertTriangle size={14} color="var(--accent-amber)" />
              异常与标记
            </span>

            {vitals.delta_fat_kg != null && (
              <span className="pill pill-emerald tabular" onClick={() => onNavigate("body")} style={{ cursor: "pointer" }}>
                纯脂 {vitals.delta_fat_kg >= 0 ? "+" : ""}{vitals.delta_fat_kg} kg
                {vitals.fat_ratio_pct != null ? ` (${vitals.fat_ratio_pct}%)` : ""}
              </span>
            )}

            {vitals.short_sleep_pct != null && (
              <span className="pill pill-blue tabular" onClick={() => onNavigate("sleep")} style={{ cursor: "pointer" }}>
                &lt;6h 睡眠 {vitals.short_sleep_pct}%
              </span>
            )}

            {highHrDays.map((d) => (
              <span key={d} className="pill pill-rose tabular" onClick={() => onNavigate("stress")} style={{ cursor: "pointer" }}>
                高心率 {d}
              </span>
            ))}

            {lowCardioDays.slice(0, 1).map((d) => (
              <span key={d} className="pill pill-amber tabular" onClick={() => onNavigate("fitness")} style={{ cursor: "pointer" }}>
                低有氧 {d}
              </span>
            ))}

            <span className="pill pill-neutral tabular" onClick={() => onNavigate("radar")} style={{ cursor: "pointer" }}>
              环境高噪音 {data.audio_events_count ?? 0} 次
            </span>
          </div>
        </div>
      </div>
    </>
  );
}
