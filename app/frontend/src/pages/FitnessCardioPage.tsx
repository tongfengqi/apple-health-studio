import { useEffect, useMemo, useRef, useState } from "react";
import { Flame, HeartPulse, MapPin, Timer } from "lucide-react";
import { api } from "../api/client";
import { chartThemeColors, EChart } from "../components/EChart";
import { MetricCard } from "../components/MetricCard";
import type { RangeKey } from "../types/health";

interface FitnessCardioPageProps {
  range: RangeKey;
  theme: "light" | "dark";
}

type SubTab = "cardio" | "workouts" | "routes" | "ecg";

function RouteCanvas({
  track,
  theme,
}: {
  track: Array<[number, number, number, number, number]>;
  theme: "light" | "dark";
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ active: boolean; sx: number; sy: number; px: number; py: number }>({
    active: false,
    sx: 0,
    sy: 0,
    px: 0,
    py: 0,
  });

  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, [track]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !track.length) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = Math.max(rect.width * dpr, 300);
    canvas.height = Math.max(rect.height * dpr, 240);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(dpr, dpr);

    const w = rect.width;
    const h = rect.height;
    ctx.clearRect(0, 0, w, h);

    // Subtle coordinate grid
    ctx.strokeStyle = theme === "dark" ? "rgba(255,255,255,0.05)" : "rgba(15,23,42,0.05)";
    ctx.lineWidth = 1;
    for (let x = 0; x < w; x += 36) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    for (let y = 0; y < h; y += 36) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    const lons = track.map((p) => p[0]);
    const lats = track.map((p) => p[1]);
    const minLon = Math.min(...lons);
    const maxLon = Math.max(...lons);
    const minLat = Math.min(...lats);
    const maxLat = Math.max(...lats);
    const midLatRad = ((minLat + maxLat) / 2) * (Math.PI / 180);
    const cosLat = Math.cos(midLatRad);

    const spanX = Math.max((maxLon - minLon) * cosLat, 1e-5);
    const spanY = Math.max(maxLat - minLat, 1e-5);
    const pad = 34;
    const baseScale = Math.min((w - pad * 2) / spanX, (h - pad * 2) / spanY);

    const cx = (minLon + maxLon) / 2;
    const cy = (minLat + maxLat) / 2;

    const project = (lon: number, lat: number): [number, number] => {
      const px = w / 2 + pan.x + (lon - cx) * cosLat * baseScale * zoom;
      const py = h / 2 + pan.y - (lat - cy) * baseScale * zoom;
      return [px, py];
    };

    const speeds = track.map((p) => p[3]);
    const maxS = Math.max(...speeds, 5);

    for (let i = 1; i < track.length; i++) {
      const [x0, y0] = project(track[i - 1][0], track[i - 1][1]);
      const [x1, y1] = project(track[i][0], track[i][1]);
      const ratio = Math.min(1, track[i][3] / maxS);
      const r = Math.round(13 + ratio * 212);
      const g = Math.round(148 - ratio * 80);
      const b = Math.round(136 - ratio * 64);
      ctx.strokeStyle = `rgb(${r},${g},${b})`;
      ctx.lineWidth = 3.2;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
    }

    // Start & End pins
    const [sx, sy] = project(track[0][0], track[0][1]);
    const [ex, ey] = project(track[track.length - 1][0], track[track.length - 1][1]);
    ctx.fillStyle = "#10b981";
    ctx.beginPath();
    ctx.arc(sx, sy, 6, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#e11d48";
    ctx.beginPath();
    ctx.arc(ex, ey, 6, 0, Math.PI * 2);
    ctx.fill();
  }, [track, zoom, pan, theme]);

  return (
    <div style={{ position: "relative", width: "100%", height: 280, borderRadius: 12, overflow: "hidden", background: "var(--bg-subtle)" }}>
      <canvas
        ref={canvasRef}
        style={{ width: "100%", height: "100%", cursor: "grab" }}
        onWheel={(e) => {
          e.preventDefault();
          const factor = e.deltaY < 0 ? 1.16 : 0.86;
          setZoom((z) => Math.min(14, Math.max(0.5, z * factor)));
        }}
        onMouseDown={(e) => {
          dragRef.current = { active: true, sx: e.clientX, sy: e.clientY, px: pan.x, py: pan.y };
        }}
        onMouseMove={(e) => {
          if (!dragRef.current.active) return;
          setPan({
            x: dragRef.current.px + (e.clientX - dragRef.current.sx),
            y: dragRef.current.py + (e.clientY - dragRef.current.sy),
          });
        }}
        onMouseUp={() => {
          dragRef.current.active = false;
        }}
        onMouseLeave={() => {
          dragRef.current.active = false;
        }}
      />
      <div
        style={{
          position: "absolute",
          bottom: 10,
          right: 12,
          fontSize: 11,
          color: "var(--text-muted)",
          background: "var(--bg-surface)",
          padding: "4px 9px",
          borderRadius: 8,
          border: "1px solid var(--border-hairline)",
        }}
      >
        滚轮缩放 · 拖拽平移 · 绿点起点 / 红点终点
      </div>
    </div>
  );
}

export function FitnessCardioPage({ range, theme }: FitnessCardioPageProps) {
  const [subTab, setSubTab] = useState<SubTab>("cardio");
  const [fitData, setFitData] = useState<any>(null);
  const [routesList, setRoutesList] = useState<any[]>([]);
  const [selectedRoute, setSelectedRoute] = useState<any>(null);
  const [ecgList, setEcgList] = useState<any[]>([]);
  const [selectedEcg, setSelectedEcg] = useState<any>(null);
  const [sportFilter, setSportFilter] = useState<string>("ALL");

  useEffect(() => {
    api.fitness(range).then(setFitData);
  }, [range]);

  useEffect(() => {
    if (subTab === "routes" && routesList.length === 0) {
      api.routes().then((res) => {
        setRoutesList(res.routes || []);
        if (res.routes?.length) {
          api.routeDetail(res.routes[0].filename).then(setSelectedRoute);
        }
      });
    } else if (subTab === "ecg" && ecgList.length === 0) {
      api.ecgList().then((res) => {
        setEcgList(res.records || []);
        if (res.records?.length) {
          api.ecgDetail(res.records[0].filename).then(setSelectedEcg);
        }
      });
    }
  }, [subTab]);

  const vo2Option = useMemo(() => {
    if (!fitData) return {};
    const c = chartThemeColors(theme);
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
      },
      legend: { top: 2, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 46, right: 46, top: 46, bottom: 32 },
      xAxis: {
        type: "category",
        data: (fitData.vo2max || []).map((x: any) => x.day),
        axisLabel: { color: c.axis, fontSize: 11 },
      },
      yAxis: {
        type: "value",
        name: "mL/kg·min",
        scale: true,
        axisLabel: { color: c.axis, fontSize: 11 },
        splitLine: { lineStyle: { color: c.grid } },
      },
      series: [
        {
          name: "VO₂ Max 最大摄氧量",
          type: "line",
          smooth: 0.25,
          lineStyle: { width: 2.5, color: "#0d9488" },
          areaStyle: { color: "rgba(13,148,136,0.10)" },
          data: (fitData.vo2max || []).map((x: any) => x.value),
        },
      ],
    };
  }, [fitData, theme]);

  const sportBarOption = useMemo(() => {
    if (!fitData?.breakdown) return {};
    const c = chartThemeColors(theme);
    const items = (fitData.breakdown as any[]).slice(0, 8);
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
      },
      grid: { left: 95, right: 24, top: 16, bottom: 26 },
      xAxis: {
        type: "value",
        name: "小时",
        axisLabel: { color: c.axis, fontSize: 11 },
        splitLine: { lineStyle: { color: c.grid } },
      },
      yAxis: {
        type: "category",
        inverse: true,
        data: items.map((x) => x.activity_cn),
        axisLabel: { color: c.text, fontSize: 11.5 },
      },
      series: [
        {
          type: "bar",
          barWidth: 16,
          itemStyle: { color: "#0284c7", borderRadius: [0, 6, 6, 0] },
          data: items.map((x) => x.duration_hr),
        },
      ],
    };
  }, [fitData, theme]);

  const routeProfileOption = useMemo(() => {
    if (!selectedRoute?.track) return {};
    const c = chartThemeColors(theme);
    const tr = selectedRoute.track as Array<[number, number, number, number, number]>;
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
      },
      legend: { top: 2, textStyle: { color: c.axis, fontSize: 11 } },
      grid: { left: 46, right: 46, top: 42, bottom: 26 },
      xAxis: {
        type: "category",
        data: tr.map((p) => `${Math.round(p[4] / 60)}m`),
        axisLabel: { color: c.axis, fontSize: 10.5 },
      },
      yAxis: [
        { type: "value", name: "速度 km/h", axisLabel: { color: "#0d9488", fontSize: 10.5 }, splitLine: { lineStyle: { color: c.grid } } },
        { type: "value", name: "海拔 m", scale: true, axisLabel: { color: "#64748b", fontSize: 10.5 }, splitLine: { show: false } },
      ],
      series: [
        {
          name: "瞬时速度 (km/h)",
          type: "line",
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 2, color: "#0d9488" },
          data: tr.map((p) => p[3]),
        },
        {
          name: "海拔 (m)",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 1.5, color: "#64748b" },
          areaStyle: { color: "rgba(100,116,139,0.12)" },
          data: tr.map((p) => p[2]),
        },
      ],
    };
  }, [selectedRoute, theme]);

  const ecgOption = useMemo(() => {
    if (!selectedEcg?.samples) return {};
    const c = chartThemeColors(theme);
    const samples: number[] = selectedEcg.samples;
    const sr = selectedEcg.sample_rate_hz || 512;
    const totalSec = samples.length / sr;
    const endPct = Math.min(100, (8.0 / Math.max(totalSec, 1)) * 100);
    return {
      backgroundColor: theme === "dark" ? "#191216" : "#fff7f8",
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 11.5 },
      },
      grid: { left: 50, right: 20, top: 32, bottom: 54 },
      dataZoom: [
        { type: "inside", start: 0, end: endPct },
        { type: "slider", start: 0, end: endPct, height: 22, bottom: 8 },
      ],
      xAxis: {
        type: "category",
        data: samples.map((_, i) => (i / sr).toFixed(2)),
        axisLabel: { color: c.axis, fontSize: 10.5, formatter: (v: string) => `${v}s` },
        splitLine: { show: true, lineStyle: { color: "rgba(225, 29, 72, 0.12)" } },
      },
      yAxis: {
        type: "value",
        name: "µV",
        scale: true,
        axisLabel: { color: c.axis, fontSize: 10.5 },
        splitLine: { lineStyle: { color: "rgba(225, 29, 72, 0.14)" } },
      },
      series: [
        {
          name: "Lead I (µV)",
          type: "line",
          showSymbol: false,
          sampling: "lttb",
          lineStyle: { width: 1.5, color: "#e11d48" },
          data: samples,
        },
      ],
    };
  }, [selectedEcg, theme]);

  if (!fitData) return <div className="card">正在加载运动与心肺模块...</div>;

  const sm = fitData.summary;
  const workouts = (fitData.workouts || []).filter(
    (w: any) => sportFilter === "ALL" || w.activity_type === sportFilter
  );

  return (
    <>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {[
          { id: "cardio", label: "心肺与三环" },
          { id: "workouts", label: `训练 (${sm.total_sessions})` },
          { id: "routes", label: "GPS 轨迹" },
          { id: "ecg", label: "心电图 ECG" },
        ].map((t) => (
          <button
            key={t.id}
            className={`seg-btn ${subTab === t.id ? "active" : ""}`}
            style={{
              background: subTab === t.id ? "var(--bg-surface)" : "var(--bg-subtle)",
              border: "1px solid var(--border-hairline)",
              padding: "7px 14px",
            }}
            onClick={() => setSubTab(t.id as SubTab)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {subTab === "cardio" && (
        <>
          <div className="grid-4">
            <MetricCard
              icon={<HeartPulse size={15} color="var(--accent-body)" />}
              label="最大摄氧量 VO₂ Max"
              accentColor="var(--accent-body)"
              value={sm.latest_vo2max != null ? sm.latest_vo2max.toFixed(1) : "--"}
              unit="mL/kg·min"
              badge={sm.latest_hrr != null ? `1分钟恢复 -${sm.latest_hrr} bpm` : undefined}
              badgeTone="teal"
              footerLeft="心肺耐力金标准"
              footerRight="Apple Watch 估算"
            />
            <MetricCard
              icon={<Flame size={15} color="var(--accent-amber)" />}
              label="区间训练总消耗"
              value={Math.round(sm.total_kcal).toLocaleString()}
              unit="kcal"
              badge={`${sm.total_sessions} 次训练`}
              badgeTone="amber"
              footerLeft={`累计训练 ${sm.total_hours} 小时`}
              footerRight="含骑行/力量/健走"
            />
            <MetricCard
              icon={<Timer size={15} color="var(--accent-emerald)" />}
              label="健身三环全满天数"
              value={sm.all_three_closed}
              unit={`/ ${sm.ring_days} 天`}
              badge={`${sm.ring_days ? Math.round((sm.all_three_closed / sm.ring_days) * 100) : 0}% 达成`}
              badgeTone="emerald"
              footerLeft={`活动环 ${sm.move_closed}天 · 锻炼环 ${sm.exercise_closed}天`}
              footerRight={`站立环 ${sm.stand_closed}天`}
            />
            <MetricCard
              icon={<MapPin size={15} color="var(--accent-sleep)" />}
              label="主力训练项目"
              value={fitData.breakdown?.[0]?.activity_cn || "--"}
              badge={fitData.breakdown?.[0] ? `${fitData.breakdown[0].sessions} 次` : undefined}
              badgeTone="blue"
              footerLeft={`累计 ${fitData.breakdown?.[0]?.duration_hr ?? 0} 小时`}
              footerRight="支持下方全轨迹回放"
            />
          </div>

          <div className="grid-2">
            <div className="card">
              <div className="card-header">
                <div className="card-title">VO₂ Max 趋势</div>
              </div>
              <EChart option={vo2Option} height={280} theme={theme} />
            </div>
            <div className="card">
              <div className="card-header">
                <div className="card-title">运动时长分布</div>
              </div>
              <EChart option={sportBarOption} height={280} theme={theme} />
            </div>
          </div>
        </>
      )}

      {subTab === "workouts" && (
        <div className="card">
          <div className="card-header">
            <div className="card-title">训练记录</div>
            <select
              className="select"
              style={{ width: 180 }}
              value={sportFilter}
              onChange={(e) => setSportFilter(e.target.value)}
            >
              <option value="ALL">全部运动类型</option>
              {(fitData.breakdown || []).map((b: any) => (
                <option key={b.activity_type} value={b.activity_type}>
                  {b.activity_cn} ({b.sessions})
                </option>
              ))}
            </select>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>日期</th>
                  <th>类型</th>
                  <th>时长 (分)</th>
                  <th>活动消耗</th>
                  <th>距离</th>
                  <th>均/最高心率</th>
                  <th>Zone1~5 分布 (分)</th>
                  <th>数据源</th>
                </tr>
              </thead>
              <tbody>
                {workouts.slice(0, 120).map((w: any) => (
                  <tr key={w.id}>
                    <td className="tabular">{w.day}</td>
                    <td style={{ fontWeight: 600 }}>{w.activity_cn}</td>
                    <td className="tabular">{w.duration_min?.toFixed(1)}</td>
                    <td className="tabular">{w.active_kcal ? `${Math.round(w.active_kcal)} kcal` : "--"}</td>
                    <td className="tabular">{w.distance_km ? `${w.distance_km.toFixed(2)} km` : "--"}</td>
                    <td className="tabular">
                      {w.avg_hr ? `${Math.round(w.avg_hr)} / ${Math.round(w.max_hr || w.avg_hr)}` : "--"}
                    </td>
                    <td className="tabular" style={{ fontSize: 11.5 }}>
                      {w.zone1_min != null
                        ? `${Math.round(w.zone1_min)} / ${Math.round(w.zone2_min || 0)} / ${Math.round(w.zone3_min || 0)} / ${Math.round(w.zone4_min || 0)} / ${Math.round(w.zone5_min || 0)}`
                        : "--"}
                    </td>
                    <td><span className="pill pill-neutral">{w.source}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === "routes" && (
        <div className="grid-1-2">
          <div className="card" style={{ maxHeight: 560, overflowY: "auto" }}>
            <div className="card-header">
              <div>
                <div className="card-title">户外 GPS 轨迹库 ({routesList.length} 条)</div>
              </div>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {routesList.map((r) => {
                const active = selectedRoute?.filename === r.filename;
                return (
                  <button
                    key={r.filename}
                    onClick={() => api.routeDetail(r.filename).then(setSelectedRoute)}
                    className={`nav-item ${active ? "active" : ""}`}
                    style={{ justifyContent: "space-between", padding: "8px 10px" }}
                  >
                    <div>
                      <div style={{ fontSize: 12.5, fontWeight: 600 }}>
                        {r.workout_day || "--"} · {r.activity_cn}
                      </div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)" }} className="tabular">
                        {r.distance_km} km · 爬升 {r.elevation_gain_m} m · {r.avg_speed_kmh} km/h
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <div className="card-title">
                  轨迹矢量回放：{selectedRoute?.workout_day || "--"} ({selectedRoute?.filename || ""})
                </div>
                <div className="card-subtitle">
                  距离 {selectedRoute?.distance_km ?? "--"} km · 爬升 {selectedRoute?.elevation_gain_m ?? "--"} m · 均速{" "}
                  {selectedRoute?.avg_speed_kmh ?? "--"} km/h · 极速 {selectedRoute?.max_speed_kmh ?? "--"} km/h
                </div>
              </div>
            </div>
            {selectedRoute?.track ? <RouteCanvas track={selectedRoute.track} theme={theme} /> : null}
            <div style={{ marginTop: 12 }}>
              <EChart option={routeProfileOption} height={190} theme={theme} />
            </div>
          </div>
        </div>
      )}

      {subTab === "ecg" && (
        <div className="grid-1-2">
          <div className="card">
            <div className="card-header">
              <div>
                <div className="card-title">Apple Watch 心电图档案 ({ecgList.length} 份)</div>
                <div className="card-subtitle">512 Hz 单导联 I 原始电压 (µV)</div>
              </div>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {ecgList.map((e) => {
                const active = selectedEcg?.filename === e.filename;
                return (
                  <button
                    key={e.filename}
                    onClick={() => api.ecgDetail(e.filename).then(setSelectedEcg)}
                    className={`nav-item ${active ? "active" : ""}`}
                    style={{ justifyContent: "space-between" }}
                  >
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 600 }}>{e.classification}</div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }} className="tabular">
                        {e.recorded_at}
                      </div>
                    </div>
                    <span className="pill pill-rose tabular">{e.avg_bpm ? `${e.avg_bpm} bpm` : "512Hz"}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div>
                <div className="card-title">
                  心电波形示波器：{selectedEcg?.classification || "--"} ({selectedEcg?.day || ""})
                </div>
                <div className="card-subtitle">
                  设备: {selectedEcg?.device} · 采样率 {selectedEcg?.sample_rate_hz} Hz · 共{" "}
                  {selectedEcg?.sample_count?.toLocaleString()} 个采样点（拖动下方滑块可精查逐搏 P-QRS-T 波形）
                </div>
              </div>
              {selectedEcg?.avg_bpm ? (
                <span className="pill pill-rose tabular">估算心率 {selectedEcg.avg_bpm} bpm</span>
              ) : null}
            </div>
            <EChart option={ecgOption} height={340} theme={theme} />
          </div>
        </div>
      )}
    </>
  );
}
