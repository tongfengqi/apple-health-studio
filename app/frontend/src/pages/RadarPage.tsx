import { useEffect, useMemo, useState } from "react";
import { Ear, Footprints, Sun, Wind } from "lucide-react";
import { api } from "../api/client";
import {
  chartThemeColors,
  EChart,
  fmtAxisDate,
  sleekDataZoom,
  sleekTooltip,
} from "../components/EChart";
import { InfoTip } from "../components/InfoTip";
import { MetricCard } from "../components/MetricCard";
import type { RangeKey } from "../types/health";

interface RadarPageProps {
  range: RangeKey;
  theme: "light" | "dark";
}

export function RadarPage({ range, theme }: RadarPageProps) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .radar(range)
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

  const neatOption = useMemo(() => {
    if (!data?.timeline) return {};
    const c = chartThemeColors(theme);
    const tl = data.timeline as any[];
    return {
      tooltip: sleekTooltip(theme),
      legend: { top: 2, itemWidth: 14, itemHeight: 8, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 50, right: 44, top: 44, bottom: 44 },
      dataZoom: sleekDataZoom(theme),
      xAxis: {
        type: "category",
        data: tl.map((d) => d.day),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 11, formatter: (v: string) => fmtAxisDate(v, tl.length) },
      },
      yAxis: [
        {
          type: "value",
          name: "步数",
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { lineStyle: { type: "dashed", color: c.grid } },
        },
        {
          type: "value",
          name: "站立(h)",
          min: 0,
          max: 20,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: "#0d9488", fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "日步数",
          type: "bar",
          yAxisIndex: 0,
          barMaxWidth: 8,
          itemStyle: {
            color: (p: any) => (Number(p.value) < 5000 ? "rgba(217,119,6,0.52)" : "rgba(2,132,199,0.52)"),
            borderRadius: [3, 3, 0, 0],
          },
          markLine: {
            silent: true,
            symbol: "none",
            data: [
              {
                yAxis: 5000,
                label: { formatter: "5,000 步", position: "insideEndTop", color: "#d97706", fontSize: 10.5 },
                lineStyle: { type: "dashed", color: "rgba(217,119,6,0.7)", width: 1.2 },
              },
            ],
          },
          data: tl.map((d) => d.steps),
        },
        {
          name: "站立小时",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.3,
          showSymbol: false,
          lineStyle: { width: 1.8, color: "#0d9488" },
          data: tl.map((d) => d.stand_hours),
        },
      ],
    };
  }, [data, theme]);

  const noiseHourlyOption = useMemo(() => {
    if (!data?.hearing?.hourly_events) return {};
    const c = chartThemeColors(theme);
    const hrs = data.hearing.hourly_events as Array<{ hour: string; count: number }>;
    return {
      tooltip: sleekTooltip(theme),
      grid: { left: 40, right: 16, top: 28, bottom: 26 },
      xAxis: {
        type: "category",
        data: hrs.map((h) => h.hour.slice(0, 2)),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 10.5, formatter: (v: string) => `${v}h` },
      },
      yAxis: {
        type: "value",
        name: "次",
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
        splitLine: { lineStyle: { type: "dashed", color: c.grid } },
      },
      series: [
        {
          name: "环境高音量预警",
          type: "bar",
          barMaxWidth: 16,
          itemStyle: { color: "#e11d48", borderRadius: [4, 4, 0, 0] },
          data: hrs.map((h) => h.count),
        },
      ],
    };
  }, [data, theme]);

  const spo2Option = useMemo(() => {
    if (!data?.timeline) return {};
    const c = chartThemeColors(theme);
    const tl = (data.timeline as any[]).filter((d) => d.spo2_avg !== null);
    return {
      tooltip: sleekTooltip(theme),
      grid: { left: 44, right: 16, top: 28, bottom: 28 },
      xAxis: {
        type: "category",
        data: tl.map((d) => d.day),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 10.5, formatter: (v: string) => fmtAxisDate(v, tl.length) },
      },
      yAxis: {
        type: "value",
        name: "%",
        min: 92,
        max: 100,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
        splitLine: { lineStyle: { type: "dashed", color: c.grid } },
      },
      series: [
        {
          name: "日均血氧",
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          lineStyle: { width: 2, color: "#2563eb" },
          areaStyle: {
            color: {
              type: "linear",
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: "rgba(37,99,235,0.16)" },
                { offset: 1, color: "rgba(37,99,235,0.0)" },
              ],
            },
          },
          data: tl.map((d) => d.spo2_avg),
        },
      ],
    };
  }, [data, theme]);

  const daylightOption = useMemo(() => {
    if (!data?.daylight?.monthly) return {};
    const c = chartThemeColors(theme);
    const m = data.daylight.monthly as Array<{ month: string; median_min: number; mean_min: number }>;
    return {
      tooltip: sleekTooltip(theme),
      legend: { top: 2, itemWidth: 14, itemHeight: 8, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 42, right: 16, top: 40, bottom: 26 },
      xAxis: {
        type: "category",
        data: m.map((x) => x.month.slice(2)),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 10.5 },
      },
      yAxis: {
        type: "value",
        name: "分",
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
        splitLine: { lineStyle: { type: "dashed", color: c.grid } },
      },
      series: [
        {
          name: "中位数",
          type: "bar",
          barMaxWidth: 18,
          itemStyle: { color: "rgba(245,158,11,0.75)", borderRadius: [4, 4, 0, 0] },
          data: m.map((x) => x.median_min),
        },
        {
          name: "均值",
          type: "line",
          smooth: 0.3,
          lineStyle: { width: 2, color: "#0284c7" },
          data: m.map((x) => x.mean_min),
        },
      ],
    };
  }, [data, theme]);

  if (loading && !data) return <div className="card">正在加载...</div>;
  if (!data) return null;

  const sed = data.sedentary;
  const hear = data.hearing;
  const spo2 = data.spo2;
  const gait = data.gait;
  const dl = data.daylight;

  return (
    <>
      {/* Only unique metrics not duplicated from Overview */}
      <div className="grid-3">
        <MetricCard
          icon={<Ear size={15} color="var(--accent-stress)" />}
          label="环境高噪音"
          accentColor="var(--accent-stress)"
          value={hear.audio_event_count}
          unit="次"
          badge={`${hear.audio_event_days} 天`}
          badgeTone={hear.audio_event_count > 50 ? "rose" : "teal"}
          footerLeft={`耳机均值 ${hear.headphone_avg_db ?? "--"} dB`}
          footerRight={`环境均值 ${hear.env_avg_db ?? "--"} dB`}
        />
        <MetricCard
          icon={<Footprints size={15} color="var(--accent-emerald)" />}
          label="步态稳定性"
          accentColor="var(--accent-emerald)"
          value={gait.steadiness_pct != null ? gait.steadiness_pct.toFixed(1) : "--"}
          unit="%"
          badge={`不对称 ${gait.asymmetry_pct ?? "--"}%`}
          badgeTone="emerald"
          footerLeft={`步速 ${gait.walking_speed_kmh ?? "--"} km/h`}
          footerRight={`步长 ${gait.step_length_cm ?? "--"} cm`}
        />
        <MetricCard
          icon={<Wind size={15} color="var(--accent-sleep)" />}
          label="低血氧排查"
          accentColor="var(--accent-sleep)"
          value={spo2.under_90_count}
          unit="次 <90%"
          badge={`<92% · ${spo2.under_92_count} 次`}
          badgeTone={spo2.under_90_count > 10 ? "amber" : "blue"}
          footerLeft={`双足支撑 ${gait.double_support_pct ?? "--"}%`}
          footerRight="单点低值多为压腕"
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              高噪音时段分布
              <InfoTip text="按 24 小时统计环境高音量预警次数，便于在通勤高峰开启降噪。" />
            </div>
          </div>
          <EChart option={noiseHourlyOption} height={245} theme={theme} />
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <Sun size={15} color="var(--accent-amber)" />
              月度自然光照
              <InfoTip text={dl.caveat} />
            </div>
            <span className="pill pill-amber">秋冬袖口遮挡偏低</span>
          </div>
          <EChart option={daylightOption} height={245} theme={theme} />
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            日常步数与站立
            <InfoTip text="橙色柱为 <5,000 步偏久坐日；步数已按 15 分钟时间槽多设备去重。" />
          </div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {(sed.weekday_steps || []).map((w: any) => (
              <span key={w.weekday} className="pill pill-neutral tabular">
                {w.weekday} {w.avg_steps}
              </span>
            ))}
          </div>
        </div>
        <EChart option={neatOption} height={250} theme={theme} />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title">血氧趋势</div>
          </div>
          <EChart option={spo2Option} height={240} theme={theme} />
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">
              血氧 &lt; 92% 明细
              <InfoTip text="孤立单点低值多为睡眠压表松动；同一晚短时间连续多次 <90% 才需关注。" />
            </div>
            <span className="pill pill-neutral tabular">近 30 条</span>
          </div>
          <div className="table-wrap" style={{ maxHeight: 240, overflowY: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>日期</th>
                  <th>时刻</th>
                  <th>血氧</th>
                  <th>分级</th>
                  <th>来源</th>
                </tr>
              </thead>
              <tbody>
                {(spo2.low_events || []).map((e: any, idx: number) => (
                  <tr key={`${e.ts}-${idx}`}>
                    <td className="tabular">{e.day}</td>
                    <td className="tabular">{e.time_str}</td>
                    <td className="tabular" style={{ fontWeight: 600 }}>{e.value.toFixed(1)}%</td>
                    <td>
                      <span className={`pill ${e.value < 90 ? "pill-rose" : "pill-amber"}`}>
                        {e.value < 90 ? "<90%" : "90-92%"}
                      </span>
                    </td>
                    <td><span className="pill pill-neutral">{e.source}</span></td>
                  </tr>
                ))}
                {(!spo2.low_events || spo2.low_events.length === 0) && (
                  <tr>
                    <td colSpan={5} style={{ color: "var(--text-muted)" }}>无低于 92% 的记录</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  );
}
