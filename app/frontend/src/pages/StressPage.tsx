import { useEffect, useMemo, useState } from "react";
import { Activity, Brain, ChevronLeft, ChevronRight, HeartPulse } from "lucide-react";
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
import type { RangeKey, StressRecord } from "../types/health";

interface StressPageProps {
  range: RangeKey;
  theme: "light" | "dark";
}

function fmtClock(ts: number): string {
  const d = new Date(ts * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function shiftDay(day: string, delta: number): string {
  if (!day) return day;
  const [y, m, d] = day.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + delta));
  return dt.toISOString().slice(0, 10);
}

export function StressPage({ range, theme }: StressPageProps) {
  const [data, setData] = useState<any>(null);
  const [insights, setInsights] = useState<any>(null);
  const [selectedDay, setSelectedDay] = useState<string>("");
  const [dayDetail, setDayDetail] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([api.stress(range), api.stressInsights()])
      .then(([sRes, iRes]) => {
        if (cancelled) return;
        setData(sRes);
        setInsights(iRes);
        const series: StressRecord[] = sRes.series || [];
        if (series.length > 0 && !selectedDay) {
          setSelectedDay(series[series.length - 1].day);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [range]);

  useEffect(() => {
    if (!selectedDay) return;
    let cancelled = false;
    api.stressDay(selectedDay).then((res) => {
      if (!cancelled) setDayDetail(res);
    });
    return () => {
      cancelled = true;
    };
  }, [selectedDay]);

  const stressSeriesOption = useMemo(() => {
    if (!data?.series) return {};
    const c = chartThemeColors(theme);
    const s = data.series as StressRecord[];
    return {
      tooltip: sleekTooltip(theme, {
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const r = s[params[0].dataIndex];
          if (!r) return "";
          return [
            `<div style="font-weight:700;margin-bottom:6px;font-family:'JetBrains Mono',monospace;">${r.day}</div>`,
            `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>压力指数</span>${monoVal(`${r.stress_score.toFixed(1)} (${r.stress_level})`)}</div>`,
            r.hrv_sdnn != null
              ? `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>HRV / 基线</span>${monoVal(`${r.hrv_sdnn.toFixed(1)} / ${r.hrv_baseline_mean?.toFixed(1) ?? "--"} ms`)}</div>`
              : "",
            r.rhr != null
              ? `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>静息心率</span>${monoVal(`${r.rhr.toFixed(0)} bpm`)}</div>`
              : "",
          ].join("");
        },
      }),
      legend: { top: 2, itemWidth: 14, itemHeight: 8, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 46, right: 48, top: 44, bottom: 44 },
      dataZoom: sleekDataZoom(theme),
      visualMap: {
        show: false,
        dimension: 1,
        seriesIndex: 0,
        pieces: [
          { lt: 30, color: "#10b981" },
          { gte: 30, lt: 55, color: "#0284c7" },
          { gte: 55, lt: 75, color: "#f59e0b" },
          { gte: 75, color: "#e11d48" },
        ],
      },
      xAxis: {
        type: "category",
        data: s.map((r) => r.day),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 11, formatter: (v: string) => fmtAxisDate(v, s.length) },
      },
      yAxis: [
        {
          type: "value",
          name: "压力",
          min: 0,
          max: 100,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { lineStyle: { type: "dashed", color: c.grid } },
        },
        {
          type: "value",
          name: "HRV (ms)",
          scale: true,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: "#0d9488", fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "压力指数",
          type: "line",
          yAxisIndex: 0,
          smooth: 0.3,
          showSymbol: false,
          lineStyle: { width: 2.2 },
          data: s.map((r) => r.stress_score),
        },
        {
          name: "HRV 60日基线",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.35,
          showSymbol: false,
          lineStyle: { width: 1.5, type: "dashed", color: "#94a3b8" },
          itemStyle: { color: "#94a3b8" },
          data: s.map((r) => r.hrv_baseline_mean),
        },
        {
          name: "当日 HRV",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.25,
          showSymbol: false,
          connectNulls: true,
          lineStyle: { width: 1.6, color: "#0d9488", opacity: 0.8 },
          itemStyle: { color: "#0d9488" },
          data: s.map((r) => r.hrv_sdnn),
        },
      ],
    };
  }, [data, theme]);

  const heatmapOption = useMemo(() => {
    if (!data?.heatmap_365d?.length) return {};
    const c = chartThemeColors(theme);
    const hm = data.heatmap_365d as Array<{ day: string; stress_score: number }>;
    const startD = hm[0].day;
    const endD = hm[hm.length - 1].day;
    return {
      tooltip: {
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
        formatter: (p: any) => `${p.value[0]}<br/>生理压力: <b>${p.value[1]}</b> / 100`,
      },
      visualMap: {
        min: 15,
        max: 85,
        type: "piecewise",
        orient: "horizontal",
        left: "center",
        bottom: 0,
        pieces: [
          { lt: 30, label: "放松 (<30)", color: "#10b981" },
          { gte: 30, lt: 55, label: "均衡 (30-54)", color: "#38bdf8" },
          { gte: 55, lt: 75, label: "偏高 (55-74)", color: "#f59e0b" },
          { gte: 75, label: "透支 (≥75)", color: "#e11d48" },
        ],
        textStyle: { color: c.axis, fontSize: 11 },
      },
      calendar: {
        top: 24,
        left: 34,
        right: 18,
        bottom: 38,
        cellSize: ["auto", 14],
        range: [startD, endD],
        itemStyle: { borderWidth: 2, borderColor: theme === "dark" ? "#131a26" : "#ffffff" },
        yearLabel: { show: false },
        dayLabel: { color: c.axis, fontSize: 10, nameMap: "ZH" },
        monthLabel: { color: c.axis, fontSize: 10.5, nameMap: "ZH" },
        splitLine: { show: false },
      },
      series: [
        {
          type: "heatmap",
          coordinateSystem: "calendar",
          itemStyle: { borderRadius: 3 },
          data: hm.map((x) => [x.day, x.stress_score]),
        },
      ],
    };
  }, [data, theme]);

  const intradayOption = useMemo(() => {
    if (!dayDetail) return {};
    const c = chartThemeColors(theme);
    const hrs = (dayDetail.heart_rate || []) as Array<{ ts: number; bpm: number }>;
    const workouts = (dayDetail.workouts || []) as Array<{
      start_ts: number;
      end_ts: number;
      activity_cn: string;
    }>;
    const events = (dayDetail.events || []) as Array<{ start_ts: number; event_type: string }>;
    const rhrBase = dayDetail.summary?.rhr_baseline_mean || 62;

    const markAreas: any[] = workouts.map((w) => [
      {
        name: w.activity_cn,
        xAxis: w.start_ts * 1000,
        itemStyle: { color: "rgba(2, 132, 199, 0.14)" },
      },
      { xAxis: w.end_ts * 1000 },
    ]);

    if (dayDetail.summary?.bedtime_ts && dayDetail.summary?.wake_ts) {
      markAreas.push([
        {
          name: "睡眠区间",
          xAxis: dayDetail.summary.bedtime_ts * 1000,
          itemStyle: { color: "rgba(99, 102, 241, 0.10)" },
        },
        { xAxis: dayDetail.summary.wake_ts * 1000 },
      ]);
    }

    const markPoints = events
      .filter((e) => e.event_type === "HighHeartRateEvent")
      .map((e) => ({
        name: "高心率预警",
        coord: [e.start_ts * 1000, rhrBase + 45],
        value: "高心率事件",
        itemStyle: { color: "#e11d48" },
      }));

    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
      },
      grid: { left: 44, right: 20, top: 26, bottom: 28 },
      xAxis: {
        type: "time",
        axisLabel: { color: c.axis, fontSize: 10.5, formatter: (v: number) => fmtClock(v / 1000) },
        splitLine: { lineStyle: { color: c.grid } },
      },
      yAxis: {
        type: "value",
        name: "bpm",
        scale: true,
        axisLabel: { color: c.axis, fontSize: 11 },
        splitLine: { lineStyle: { color: c.grid } },
      },
      series: [
        {
          name: "全天心率",
          type: "line",
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 1.8, color: "#e11d48" },
          markLine: {
            silent: true,
            symbol: "none",
            data: [
              {
                yAxis: Math.round(rhrBase + 22),
                label: { formatter: "日间压力唤醒阈值", position: "insideEndTop", color: "#d97706", fontSize: 10.5 },
                lineStyle: { type: "dashed", color: "#d97706" },
              },
            ],
          },
          markArea: { data: markAreas, label: { color: c.axis, fontSize: 10 } },
          markPoint: { data: markPoints },
          data: hrs.map((h) => [h.ts * 1000, h.bpm]),
        },
      ],
    };
  }, [dayDetail, theme]);

  if (loading && !data) return <div className="card">正在加载...</div>;
  if (!data) return null;

  const latest: StressRecord | null = data.latest;
  const dist = data.distribution || {};
  const highStressDays = [...(data.series as StressRecord[])]
    .sort((a, b) => b.stress_score - a.stress_score)
    .slice(0, 4);

  const dSum = dayDetail?.summary;

  return (
    <>
      <div className="grid-4">
        <MetricCard
          icon={<Activity size={15} color="var(--accent-stress)" />}
          label="最新压力"
          accentColor="var(--accent-stress)"
          value={latest ? latest.stress_score.toFixed(1) : "--"}
          unit="/ 100"
          badge={latest?.stress_level || "--"}
          badgeTone={
            latest && latest.stress_score >= 70
              ? "rose"
              : latest && latest.stress_score >= 55
              ? "amber"
              : "emerald"
          }
          footerLeft={`恢复度 ${latest?.recovery_score ?? "--"}%`}
          footerRight={latest?.day || "--"}
        />
        <MetricCard
          icon={<HeartPulse size={15} color="var(--accent-body)" />}
          label="区间均值"
          value={data.avg_stress?.toFixed(1) ?? "--"}
          unit="分"
          badge={`恢复 ${data.avg_recovery?.toFixed(1) ?? "--"}%`}
          badgeTone="teal"
          footerLeft={`放松 ${dist["放松恢复"] ?? 0}d · 均衡 ${dist["平稳均衡"] ?? 0}d`}
          footerRight={`高压 ${dist["高压透支"] ?? 0}d`}
        />
        <MetricCard
          label="HRV 个人基线"
          value={latest?.hrv_baseline_mean ? latest.hrv_baseline_mean.toFixed(1) : "--"}
          unit="ms"
          badge={`RHR ${latest?.rhr_baseline_mean?.toFixed(1) ?? "--"}`}
          badgeTone="blue"
          footerLeft="60 日动态基线"
          footerRight="排除训练心率"
        />
        <MetricCard
          icon={<Brain size={15} color="var(--accent-amber)" />}
          label="日间静坐心率"
          value={latest?.daytime_nonworkout_hr_avg ?? "--"}
          unit="bpm"
          badge={latest?.daytime_arousal_min != null ? `唤醒 ~${latest.daytime_arousal_min}m` : undefined}
          badgeTone="amber"
          footerLeft="非运动时段"
          footerRight="交感唤醒参考"
        />
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            365 天压力日历
            <InfoTip text="以个人 60 日基线为基准（正常均衡约 45 分），点击任意日期查看当天 24 小时心率与归因。" />
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {Array.from(
              new Map<string, any>(
                (data.notable_events || [])
                  .filter((e: any) => e.event_type === "HighHeartRateEvent")
                  .map((e: any) => [e.day, e])
              ).values()
            )
              .slice(0, 2)
              .map((e: any) => (
                <button
                  key={e.day}
                  className={`tag-chip ${selectedDay === e.day ? "active" : ""}`}
                  onClick={() => setSelectedDay(e.day)}
                >
                  高心率日 {e.day}
                </button>
              ))}
            {highStressDays.slice(0, 2).map((d) => (
              <button
                key={d.day}
                className={`tag-chip ${selectedDay === d.day ? "active" : ""}`}
                onClick={() => setSelectedDay(d.day)}
              >
                峰值 {d.day} ({d.stress_score})
              </button>
            ))}
          </div>
        </div>
        <EChart
          option={heatmapOption}
          height={185}
          theme={theme}
          onChartClick={(p) => {
            if (Array.isArray(p?.value) && p.value[0]) {
              setSelectedDay(String(p.value[0]));
            }
          }}
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              压力与 HRV 趋势
              <InfoTip text="点击任意日期可切换右侧全天心率波形。" />
            </div>
          </div>
          <EChart
            option={stressSeriesOption}
            height={275}
            theme={theme}
            onChartClick={(p) => {
              if (p?.name) setSelectedDay(p.name);
            }}
          />
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">
              24h 心率
              <InfoTip text="蓝色区为运动时段，紫色区为睡眠时段，虚线为日间静坐心率唤醒阈值。" />
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <button
                className="icon-btn"
                style={{ width: 28, height: 28 }}
                title="前一天"
                onClick={() => setSelectedDay((d) => shiftDay(d, -1))}
              >
                <ChevronLeft size={14} />
              </button>
              <input
                type="date"
                className="input tabular"
                value={selectedDay}
                max={latest?.day || undefined}
                onChange={(e) => {
                  if (e.target.value) setSelectedDay(e.target.value);
                }}
                style={{ width: 132, padding: "4px 8px", fontSize: 12 }}
              />
              <button
                className="icon-btn"
                style={{ width: 28, height: 28 }}
                title="后一天"
                disabled={Boolean(latest?.day && selectedDay >= latest.day)}
                onClick={() => setSelectedDay((d) => shiftDay(d, 1))}
              >
                <ChevronRight size={14} />
              </button>
              {dSum?.stress_score != null && (
                <span
                  className={`pill tabular ${
                    dSum.stress_score >= 70 ? "pill-rose" : dSum.stress_score >= 55 ? "pill-amber" : "pill-emerald"
                  }`}
                >
                  {dSum.stress_score} · {dSum.stress_level}
                </span>
              )}
            </div>
          </div>
          <EChart option={intradayOption} height={275} theme={theme} />
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            压力诱因对照
            <InfoTip text="基于历史配对样本统计不同作息与活动对次日生理指标的影响。" />
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          {(insights?.triggers || []).map((tr: any) => {
            const META: Record<string, { label: string; cond: string; deltaUnit: string; deltaLabel: string; higherIsBad: boolean }> = {
              late_bedtime: { label: "熬夜入睡", cond: ">01:00 vs ≤23:45", deltaUnit: "分", deltaLabel: "次日压力", higherIsBad: true },
              short_sleep: { label: "睡眠不足", cond: "<6h vs ≥7.5h", deltaUnit: "分", deltaLabel: "次日压力", higherIsBad: true },
              daylight_shield: { label: "户外日照", cond: "≥30m vs <15m", deltaUnit: "分", deltaLabel: "次日压力", higherIsBad: true },
              exercise_recovery: { label: "中度运动", cond: "300–650 kcal", deltaUnit: "%", deltaLabel: "次日恢复", higherIsBad: false },
            };
            const m = META[tr.id] || { label: tr.title, cond: "", deltaUnit: "", deltaLabel: "影响", higherIsBad: true };
            const val = Number(tr.impact_score ?? 0);
            const isBad = m.higherIsBad ? val > 0.5 : val < -0.5;
            const isGood = m.higherIsBad ? val < -0.5 : val > 0.5;
            const deltaColor = isBad ? "var(--accent-stress)" : isGood ? "var(--accent-emerald)" : "var(--text-primary)";

            return (
              <div
                key={tr.id}
                style={{
                  padding: "14px 16px",
                  borderRadius: 12,
                  background: "var(--bg-subtle)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 10,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <span style={{ fontSize: 13.5, fontWeight: 700 }}>{m.label}</span>
                  <span className="pill pill-neutral tabular" style={{ fontSize: 11 }}>{m.cond}</span>
                </div>

                <div style={{ display: "flex", alignItems: "baseline", gap: 6 }}>
                  <span className="tabular" style={{ fontSize: 24, fontWeight: 700, color: deltaColor, lineHeight: 1.1 }}>
                    {val > 0 ? `+${val}` : val}
                  </span>
                  <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {m.deltaUnit} · {m.deltaLabel}
                  </span>
                </div>

                <div style={{ display: "flex", flexDirection: "column", gap: 4, borderTop: "1px solid var(--border-hairline)", paddingTop: 8 }}>
                  {(tr.metrics || []).map((item: any, idx: number) => (
                    <div
                      key={idx}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: 12,
                        color: "var(--text-secondary)",
                      }}
                    >
                      <span>{item.name.replace("次日", "").replace("夜间", "")}</span>
                      <span className="tabular">
                        <b style={{ color: "var(--text-primary)" }}>{item.a}</b>
                        <span style={{ color: "var(--text-muted)" }}> / {item.b} {item.unit}</span>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}
