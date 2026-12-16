import { useEffect, useMemo, useState } from "react";
import * as echarts from "echarts";
import { Clock, Moon, Sparkles } from "lucide-react";
import { api } from "../api/client";
import {
  chartThemeColors,
  EChart,
  fmtAxisDate,
  fmtHoursHM,
  monoVal,
  sleekDataZoom,
  sleekTooltip,
} from "../components/EChart";
import { InfoTip } from "../components/InfoTip";
import { MetricCard } from "../components/MetricCard";
import type { RangeKey, SleepNight } from "../types/health";

interface SleepPageProps {
  range: RangeKey;
  theme: "light" | "dark";
}

function fmtOffsetClock(off: number | null | undefined): string {
  if (off == null) return "--:--";
  const tot = ((Math.round(off * 60) % 1440) + 1440) % 1440;
  return `${String(Math.floor(tot / 60)).padStart(2, "0")}:${String(tot % 60).padStart(2, "0")}`;
}

function fmtEpochTime(ts: number): string {
  const d = new Date(ts * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

const STAGE_LEVEL: Record<string, number> = {
  Deep: 0,
  Core: 1,
  Unspecified: 1,
  REM: 2,
  Awake: 3,
};

const STAGE_COLOR: Record<string, string> = {
  Deep: "#1e40af",
  Core: "#3b82f6",
  Unspecified: "#60a5fa",
  REM: "#0ea5e9",
  Awake: "#f43f5e",
};

export function SleepPage({ range, theme }: SleepPageProps) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedDay, setSelectedDay] = useState<string>("");
  const [nightDetail, setNightDetail] = useState<any>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .sleep(range)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        const nights: SleepNight[] = res.nights || [];
        if (nights.length > 0) {
          const staged = [...nights].reverse().find((n) => n.deep_min + n.rem_min > 0);
          setSelectedDay((staged || nights[nights.length - 1]).day);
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
    api.sleepNight(selectedDay).then((res) => {
      if (!cancelled) setNightDetail(res);
    });
    return () => {
      cancelled = true;
    };
  }, [selectedDay]);

  const stageStackOption = useMemo(() => {
    if (!data?.nights) return {};
    const c = chartThemeColors(theme);
    const nights = data.nights as SleepNight[];
    return {
      tooltip: sleekTooltip(theme, {
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const n = nights[params[0].dataIndex];
          if (!n) return "";
          return [
            `<div style="font-weight:700;margin-bottom:6px;font-family:'JetBrains Mono',monospace;">${n.day}</div>`,
            `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>总睡眠</span>${monoVal(fmtHoursHM(n.total_sleep_min / 60))}</div>`,
            `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>深睡 / REM / 核心</span>${monoVal(`${Math.round(n.deep_min)}m / ${Math.round(n.rem_min)}m / ${Math.round(n.core_min)}m`)}</div>`,
            `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>入睡 → 醒来</span>${monoVal(`${fmtOffsetClock(n.bedtime_offset_hr)} → ${fmtOffsetClock(n.wake_offset_hr)}`)}</div>`,
            `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>睡眠评分</span>${monoVal(`${n.sleep_score} 分`)}</div>`,
          ].join("");
        },
      }),
      legend: { top: 2, itemWidth: 14, itemHeight: 8, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 44, right: 44, top: 44, bottom: 44 },
      dataZoom: sleekDataZoom(theme),
      xAxis: {
        type: "category",
        data: nights.map((n) => n.day),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: c.axis, fontSize: 11, formatter: (v: string) => fmtAxisDate(v, nights.length) },
      },
      yAxis: [
        {
          type: "value",
          name: "小时",
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { lineStyle: { type: "dashed", color: c.grid } },
        },
        {
          type: "value",
          name: "评分",
          min: 20,
          max: 100,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: "#0d9488", fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "深睡",
          type: "bar",
          stack: "sleep",
          barMaxWidth: 10,
          itemStyle: { color: "#1e3a8a" },
          data: nights.map((n) => +(n.deep_min / 60).toFixed(2)),
        },
        {
          name: "核心",
          type: "bar",
          stack: "sleep",
          barMaxWidth: 10,
          itemStyle: { color: "#3b82f6" },
          data: nights.map((n) => +(n.core_min / 60).toFixed(2)),
        },
        {
          name: "REM",
          type: "bar",
          stack: "sleep",
          barMaxWidth: 10,
          itemStyle: { color: "#38bdf8", borderRadius: [2, 2, 0, 0] },
          markLine: {
            silent: true,
            symbol: "none",
            data: [
              {
                yAxis: 7.5,
                label: { formatter: "7.5h 目标", position: "insideEndTop", color: "#2563eb", fontSize: 10 },
                lineStyle: { type: "dashed", color: "rgba(37,99,235,0.45)", width: 1.2 },
              },
            ],
          },
          data: nights.map((n) => +(n.rem_min / 60).toFixed(2)),
        },
        {
          name: "未分期",
          type: "bar",
          stack: "sleep",
          barMaxWidth: 10,
          itemStyle: { color: "#93c5fd", borderRadius: [2, 2, 0, 0] },
          data: nights.map((n) => +(n.unspecified_min / 60).toFixed(2)),
        },
        {
          name: "评分",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.35,
          showSymbol: false,
          lineStyle: { width: 2, color: "#0d9488" },
          data: nights.map((n) => n.sleep_score),
        },
      ],
    };
  }, [data, theme]);

  const rhythmOption = useMemo(() => {
    if (!data?.nights) return {};
    const c = chartThemeColors(theme);
    const nights = data.nights as SleepNight[];
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const idx = params[0].dataIndex;
          const n = nights[idx];
          return `<b>${n.day}</b><br/>入睡: ${fmtOffsetClock(n.bedtime_offset_hr)}<br/>醒来: ${fmtOffsetClock(n.wake_offset_hr)}<br/>7日累计睡眠债: ${n.sleep_debt_7d_hr ?? 0} h`;
        },
      },
      legend: { top: 2, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 52, right: 48, top: 48, bottom: 32 },
      xAxis: { type: "category", data: nights.map((n) => n.day), axisLabel: { color: c.axis, fontSize: 11 } },
      yAxis: [
        {
          type: "value",
          name: "作息时刻",
          min: -3,
          max: 12,
          axisLabel: {
            color: c.axis,
            fontSize: 11,
            formatter: (v: number) => fmtOffsetClock(v),
          },
          splitLine: { lineStyle: { color: c.grid } },
        },
        {
          type: "value",
          name: "7日睡眠债(h)",
          axisLabel: { color: "#e11d48", fontSize: 11 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "入睡时间",
          type: "line",
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 2, color: "#6366f1" },
          data: nights.map((n) => n.bedtime_offset_hr),
        },
        {
          name: "醒来时间",
          type: "line",
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 2, color: "#0ea5e9" },
          data: nights.map((n) => n.wake_offset_hr),
        },
        {
          name: "7日睡眠债 (h)",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 1.8, color: "#e11d48" },
          areaStyle: { color: "rgba(225,29,72,0.08)" },
          data: nights.map((n) => n.sleep_debt_7d_hr),
        },
      ],
    };
  }, [data, theme]);

  const hypnogramOption = useMemo(() => {
    if (!nightDetail) return {};
    const c = chartThemeColors(theme);
    const segs = (nightDetail.segments || []) as Array<{
      start_ts: number;
      end_ts: number;
      stage: string;
    }>;
    const hrs = (nightDetail.heart_rate || []) as Array<{ ts: number; bpm: number }>;

    const customData = segs
      .filter((s) => s.stage in STAGE_LEVEL)
      .map((s) => [s.start_ts * 1000, s.end_ts * 1000, STAGE_LEVEL[s.stage], s.stage]);

    const stageNames = ["深睡 Deep", "核心 Core", "REM 眼动", "清醒 Awake"];

    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "cross" },
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
      },
      grid: { left: 74, right: 48, top: 36, bottom: 32 },
      xAxis: {
        type: "time",
        axisLabel: {
          color: c.axis,
          fontSize: 11,
          formatter: (val: number) => fmtEpochTime(val / 1000),
        },
        splitLine: { lineStyle: { color: c.grid } },
      },
      yAxis: [
        {
          type: "value",
          min: -0.5,
          max: 3.5,
          interval: 1,
          axisLabel: {
            color: c.axis,
            fontSize: 11,
            formatter: (v: number) => stageNames[Math.round(v)] || "",
          },
          splitLine: { lineStyle: { color: c.grid } },
        },
        {
          type: "value",
          name: "心率 bpm",
          scale: true,
          axisLabel: { color: "#e11d48", fontSize: 11 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "睡眠分期",
          type: "custom",
          yAxisIndex: 0,
          renderItem: (_params: any, apiObj: any) => {
            const start = apiObj.coord([apiObj.value(0), apiObj.value(2)]);
            const end = apiObj.coord([apiObj.value(1), apiObj.value(2)]);
            const h = apiObj.size([0, 1])[1] * 0.62;
            const stage = String(apiObj.value(3));
            const rectShape = echarts.graphic.clipRectByRect(
              {
                x: start[0],
                y: start[1] - h / 2,
                width: Math.max(end[0] - start[0], 2),
                height: h,
              },
              {
                x: _params.coordSys.x,
                y: _params.coordSys.y,
                width: _params.coordSys.width,
                height: _params.coordSys.height,
              }
            );
            return (
              rectShape && {
                type: "rect",
                shape: { ...rectShape, r: 3 },
                style: { fill: STAGE_COLOR[stage] || "#3b82f6", opacity: 0.88 },
              }
            );
          },
          encode: { x: [0, 1], y: 2 },
          data: customData,
        },
        {
          name: "夜间心率",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 1.8, color: "#e11d48" },
          itemStyle: { color: "#e11d48" },
          data: hrs.map((h) => [h.ts * 1000, h.bpm]),
        },
      ],
    };
  }, [nightDetail, theme]);

  if (loading && !data) return <div className="card">正在加载睡眠实验室...</div>;
  if (!data) return null;

  const sm = data.summary;
  const sj = sm.social_jetlag || {};
  const nd = nightDetail?.night as SleepNight | undefined;

  return (
    <>
      <div className="grid-4">
        <MetricCard
          icon={<Moon size={15} color="var(--accent-sleep)" />}
          label="平均睡眠"
          accentColor="var(--accent-sleep)"
          value={sm.avg_sleep_hr?.toFixed(2) ?? "--"}
          unit="h"
          badge={`均分 ${sm.avg_score?.toFixed(0) ?? "--"}`}
          badgeTone="blue"
          footerLeft={`${sm.nights_count} 晚`}
          footerRight={`效率 ${sm.avg_efficiency?.toFixed(1) ?? "--"}%`}
        />
        <MetricCard
          label="深睡 + REM"
          value={Math.round(sm.avg_deep_min + sm.avg_rem_min)}
          unit="分"
          badge={`深睡 ${Math.round(sm.avg_deep_min)}m`}
          badgeTone="blue"
          footerLeft={`REM ${Math.round(sm.avg_rem_min)}m`}
          footerRight={`核心 ${Math.round(sm.avg_core_min)}m`}
        />
        <MetricCard
          icon={<Clock size={15} color="var(--accent-body)" />}
          label="入睡中位"
          value={fmtOffsetClock(sm.avg_bedtime_offset)}
          badge={`醒来 ${fmtOffsetClock(sm.avg_wake_offset)}`}
          badgeTone="teal"
          footerLeft="节律波动"
          footerRight={`±${Math.round((sm.bedtime_std_hr || 0) * 60)}m`}
        />
        <MetricCard
          label="社会时差"
          value={sj.jetlag_min ?? "--"}
          unit="分"
          badge={sj.jetlag_min > 60 ? "偏大" : "稳定"}
          badgeTone={sj.jetlag_min > 60 ? "amber" : "emerald"}
          footerLeft={`工作日 ${fmtOffsetClock(sj.weekday_bedtime_offset)}`}
          footerRight={`周末 ${fmtOffsetClock(sj.weekend_bedtime_offset)}`}
        />
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            睡眠结构与评分
            <InfoTip text="点击任意柱状条可切换下方单晚睡眠分期与夜间心率图。" />
          </div>
        </div>
        <EChart
          option={stageStackOption}
          height={290}
          theme={theme}
          onChartClick={(p) => {
            if (p?.name) setSelectedDay(p.name);
          }}
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              作息节律与睡眠债
              <InfoTip text="红色面积为近 7 天相对 7.5 小时目标的累计睡眠缺口。" />
            </div>
          </div>
          <EChart option={rhythmOption} height={260} theme={theme} />
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">
              <Sparkles size={15} color="var(--accent-sleep)" />
              单晚分期 · {selectedDay || "--"}
            </div>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              {nd && (
                <span className="pill pill-neutral tabular">
                  {(nd.total_sleep_min / 60).toFixed(1)}h · 最低心率 {nd.sleeping_hr_min ?? "--"} · 血氧 {nd.spo2_avg ?? "--"}%
                </span>
              )}
              {nd && <span className="pill pill-blue tabular">{nd.sleep_score} 分</span>}
            </div>
          </div>
          <EChart option={hypnogramOption} height={260} theme={theme} />
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">夜间明细</div>
          <span className="pill pill-neutral tabular">近 25 晚</span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>醒来日期</th>
                <th>入睡 / 醒来</th>
                <th>总睡眠</th>
                <th>深睡 / REM / 核心 (分)</th>
                <th>效率</th>
                <th>夜间最低/均心率</th>
                <th>夜间 HRV</th>
                <th>血氧 / 呼吸</th>
                <th>评分</th>
              </tr>
            </thead>
            <tbody>
              {[...(data.nights as SleepNight[])]
                .reverse()
                .slice(0, 25)
                .map((n) => (
                  <tr
                    key={n.day}
                    className={`clickable ${selectedDay === n.day ? "selected" : ""}`}
                    onClick={() => setSelectedDay(n.day)}
                  >
                    <td className="tabular" style={{ fontWeight: 600 }}>{n.day}</td>
                    <td className="tabular">
                      {fmtOffsetClock(n.bedtime_offset_hr)} → {fmtOffsetClock(n.wake_offset_hr)}
                    </td>
                    <td className="tabular">{(n.total_sleep_min / 60).toFixed(2)} h</td>
                    <td className="tabular">
                      {Math.round(n.deep_min)} / {Math.round(n.rem_min)} / {Math.round(n.core_min)}
                    </td>
                    <td className="tabular">{n.efficiency_pct.toFixed(1)}%</td>
                    <td className="tabular">
                      {n.sleeping_hr_min ?? "--"} / {n.sleeping_hr_avg ?? "--"}
                    </td>
                    <td className="tabular">{n.nocturnal_hrv ? `${n.nocturnal_hrv} ms` : "--"}</td>
                    <td className="tabular">
                      {n.spo2_avg ? `${n.spo2_avg}%` : "--"} / {n.resp_rate_avg ?? "--"}
                    </td>
                    <td>
                      <span
                        className={`pill tabular ${
                          n.sleep_score >= 82 ? "pill-emerald" : n.sleep_score >= 68 ? "pill-blue" : "pill-amber"
                        }`}
                      >
                        {n.sleep_score}
                      </span>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
