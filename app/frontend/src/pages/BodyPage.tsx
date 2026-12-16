import { useEffect, useMemo, useState } from "react";
import { Plus, Scale, TrendingDown } from "lucide-react";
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
import type { BodyRecord, RangeKey } from "../types/health";

interface BodyPageProps {
  range: RangeKey;
  theme: "light" | "dark";
  onDataChanged: () => void;
}

export function BodyPage({ range, theme, onDataChanged }: BodyPageProps) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [formDay, setFormDay] = useState(() => new Date().toISOString().slice(0, 10));
  const [formWeight, setFormWeight] = useState("");
  const [formFat, setFormFat] = useState("");
  const [saving, setSaving] = useState(false);
  const [errMsg, setErrMsg] = useState("");

  const load = () => {
    setLoading(true);
    api
      .body(range)
      .then((res) => setData(res))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, [range]);

  const weightOption = useMemo(() => {
    if (!data?.series) return {};
    const c = chartThemeColors(theme);
    const s = data.series as BodyRecord[];
    return {
      tooltip: sleekTooltip(theme, {
        formatter: (params: any[]) => {
          if (!params?.length) return "";
          const r = s[params[0].dataIndex];
          if (!r) return "";
          return [
            `<div style="font-weight:700;margin-bottom:6px;font-family:'JetBrains Mono',monospace;">${r.day}</div>`,
            `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>实测体重</span>${monoVal(`${r.weight_kg.toFixed(2)} kg`)}</div>`,
            `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>7日均线 EMA7</span>${monoVal(`${r.weight_ema7.toFixed(2)} kg`)}</div>`,
            r.body_fat_pct != null
              ? `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>体脂率</span>${monoVal(`${r.body_fat_pct.toFixed(1)}%`)}</div>`
              : "",
            r.lean_mass_kg != null
              ? `<div style="display:flex;justify-content:space-between;line-height:1.7;"><span>去脂 / 脂肪</span>${monoVal(`${r.lean_mass_kg.toFixed(1)} / ${r.fat_mass_kg?.toFixed(1) ?? "--"} kg`)}</div>`
              : "",
          ].join("");
        },
      }),
      legend: { top: 2, itemWidth: 14, itemHeight: 8, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 46, right: 48, top: 44, bottom: 44 },
      dataZoom: sleekDataZoom(theme),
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
          name: "kg",
          scale: true,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: c.axis, fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { lineStyle: { type: "dashed", color: c.grid } },
        },
        {
          type: "value",
          name: "体脂 %",
          scale: true,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: "#d97706", fontSize: 11, fontFamily: "JetBrains Mono, monospace" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "实测体重",
          type: "scatter",
          yAxisIndex: 0,
          symbolSize: 5.5,
          itemStyle: { color: "rgba(13, 148, 136, 0.36)" },
          data: s.map((r) => r.weight_kg),
        },
        {
          name: "7日均线 (EMA7)",
          type: "line",
          yAxisIndex: 0,
          smooth: 0.35,
          showSymbol: false,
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
          markPoint: {
            symbol: "roundRect",
            symbolSize: [44, 20],
            symbolOffset: [0, -14],
            label: {
              fontSize: 10,
              fontFamily: "JetBrains Mono, monospace",
              color: "#fff",
              formatter: (p: any) => Number(p.value).toFixed(1),
            },
            data: [
              { type: "max", name: "峰值", itemStyle: { color: "#64748b", borderRadius: 6 } },
              { type: "min", name: "最低", itemStyle: { color: "#0d9488", borderRadius: 6 } },
            ],
          },
          data: s.map((r) => r.weight_ema7),
        },
        {
          name: "14日趋势 (EMA14)",
          type: "line",
          yAxisIndex: 0,
          smooth: 0.35,
          showSymbol: false,
          lineStyle: { width: 1.6, type: "dashed", color: "#0284c7", opacity: 0.8 },
          itemStyle: { color: "#0284c7" },
          data: s.map((r) => r.weight_ema14),
        },
        {
          name: "体脂均线 (%)",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.35,
          showSymbol: false,
          connectNulls: true,
          lineStyle: { width: 2, color: "#d97706" },
          itemStyle: { color: "#d97706" },
          data: s.map((r) => r.body_fat_ema7),
        },
      ],
    };
  }, [data, theme]);

  const compOption = useMemo(() => {
    if (!data?.series) return {};
    const c = chartThemeColors(theme);
    const s = (data.series as BodyRecord[]).filter((r) => r.lean_mass_kg !== null && r.fat_mass_kg !== null);
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
      },
      legend: { top: 2, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 48, right: 48, top: 48, bottom: 32 },
      xAxis: { type: "category", data: s.map((r) => r.day), axisLabel: { color: c.axis, fontSize: 11 } },
      yAxis: [
        {
          type: "value",
          name: "质量 (kg)",
          scale: true,
          axisLabel: { color: c.axis, fontSize: 11 },
          splitLine: { lineStyle: { color: c.grid } },
        },
        {
          type: "value",
          name: "FFMI",
          scale: true,
          axisLabel: { color: "#2563eb", fontSize: 11 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "去脂体重 (kg)",
          type: "line",
          yAxisIndex: 0,
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 2.4, color: "#059669" },
          areaStyle: { color: "rgba(5,150,105,0.10)" },
          data: s.map((r) => r.lean_mass_kg),
        },
        {
          name: "纯脂肪重 (kg)",
          type: "line",
          yAxisIndex: 0,
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 2.4, color: "#e11d48" },
          areaStyle: { color: "rgba(225,29,72,0.08)" },
          data: s.map((r) => r.fat_mass_kg),
        },
        {
          name: "去脂体重指数 (FFMI)",
          type: "line",
          yAxisIndex: 1,
          smooth: 0.25,
          showSymbol: false,
          lineStyle: { width: 1.6, type: "dotted", color: "#2563eb" },
          data: s.map((r) => r.ffmi),
        },
      ],
    };
  }, [data, theme]);

  const activityOption = useMemo(() => {
    if (!data?.weekly_activity) return {};
    const c = chartThemeColors(theme);
    const w = data.weekly_activity as any[];
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: c.tooltipBg,
        borderColor: c.tooltipBorder,
        textStyle: { color: c.text, fontSize: 12 },
      },
      legend: { top: 2, textStyle: { color: c.axis, fontSize: 11.5 } },
      grid: { left: 48, right: 48, top: 48, bottom: 32 },
      xAxis: { type: "category", data: w.map((x) => x.week), axisLabel: { color: c.axis, fontSize: 10.5 } },
      yAxis: [
        {
          type: "value",
          name: "日均活动kcal",
          axisLabel: { color: c.axis, fontSize: 11 },
          splitLine: { lineStyle: { color: c.grid } },
        },
        {
          type: "value",
          name: "周体重EMA",
          scale: true,
          axisLabel: { color: "#0d9488", fontSize: 11 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "周日均活动消耗 (kcal)",
          type: "bar",
          yAxisIndex: 0,
          itemStyle: { color: "rgba(2, 132, 199, 0.35)", borderRadius: [4, 4, 0, 0] },
          data: w.map((x) => x.avg_active_kcal),
        },
        {
          name: "体重均线 (kg)",
          type: "line",
          yAxisIndex: 1,
          connectNulls: true,
          smooth: 0.25,
          lineStyle: { width: 2.5, color: "#0d9488" },
          data: w.map((x) => x.weight_ema7),
        },
      ],
    };
  }, [data, theme]);

  const submitManual = async () => {
    const w = parseFloat(formWeight);
    const f = formFat.trim() ? parseFloat(formFat) : null;
    if (isNaN(w)) {
      setErrMsg("请输入有效体重 (kg)");
      return;
    }
    setSaving(true);
    setErrMsg("");
    try {
      await api.addManualBody({ day: formDay, weight_kg: w, body_fat_pct: f });
      setShowModal(false);
      setFormWeight("");
      setFormFat("");
      load();
      onDataChanged();
    } catch (e: any) {
      setErrMsg(e.message);
    } finally {
      setSaving(false);
    }
  };

  if (loading && !data) return <div className="card">正在加载体成分数据...</div>;
  if (!data) return null;

  const latest: BodyRecord | null = data.latest;
  const decomp = data.decomposition;

  return (
    <>
      <div className="grid-4">
        <MetricCard
          icon={<Scale size={15} color="var(--accent-body)" />}
          label={`体重 · ${latest?.day ?? "--"}`}
          accentColor="var(--accent-body)"
          value={latest ? latest.weight_kg.toFixed(2) : "--"}
          unit="kg"
          badge={latest ? `BMI ${latest.bmi}` : undefined}
          badgeTone="teal"
          footerLeft={latest?.source || "--"}
          footerRight={`EMA7 ${latest?.weight_ema7 ?? "--"}`}
        />
        <MetricCard
          label="体脂率"
          value={latest?.body_fat_pct != null ? latest.body_fat_pct.toFixed(1) : "--"}
          unit="%"
          badge={latest?.fat_mass_kg != null ? `脂肪 ${latest.fat_mass_kg.toFixed(1)} kg` : undefined}
          badgeTone="amber"
          footerLeft={`EMA7 ${latest?.body_fat_ema7 ?? "--"}%`}
          footerRight={latest?.day || "--"}
        />
        <MetricCard
          label="去脂体重"
          value={latest?.lean_mass_kg != null ? latest.lean_mass_kg.toFixed(1) : "--"}
          unit="kg"
          badge={latest?.ffmi != null ? `FFMI ${latest.ffmi.toFixed(2)}` : undefined}
          badgeTone="emerald"
          footerLeft={`身高 ${data.height_cm} cm`}
          footerRight={`称重 ${data.total_weigh_ins} 次`}
        />
        <MetricCard
          icon={<TrendingDown size={15} color="var(--accent-emerald)" />}
          label="区间纯脂变化"
          value={decomp?.delta_fat_kg != null ? `${decomp.delta_fat_kg >= 0 ? "+" : ""}${decomp.delta_fat_kg}` : "--"}
          unit="kg"
          badge={decomp?.fat_loss_quality_pct != null ? `纯脂 ${decomp.fat_loss_quality_pct}%` : undefined}
          badgeTone="emerald"
          footerLeft={`总变动 ${decomp?.delta_weight_raw ?? "--"} kg`}
          footerRight={`${decomp?.weekly_rate_kg ?? "--"} kg/周`}
        />
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            体重与体脂趋势
            <InfoTip text="散点为单日称重，实线为剔除水分波动后的 7 日/14 日指数平滑均线。" />
          </div>
          <button className="btn btn-primary" onClick={() => setShowModal(true)}>
            <Plus size={14} />
            记录体重
          </button>
        </div>
        <EChart option={weightOption} height={320} theme={theme} />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              体成分拆解
              <InfoTip text="对比纯脂肪重与去脂体重变化，FFMI（无脂体重指数）越高代表肌肉保留越好。" />
            </div>
          </div>
          <EChart option={compOption} height={270} theme={theme} />
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">
              活动消耗与体重
              <InfoTip text="每周日均活动热量（柱）与同期平滑体重趋势（线）对照。" />
            </div>
          </div>
          <EChart option={activityOption} height={270} theme={theme} />
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">称重记录</div>
          <span className="pill pill-neutral tabular">近 25 次</span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>日期</th>
                <th>实测体重 (kg)</th>
                <th>7日均线 (kg)</th>
                <th>体脂率 (%)</th>
                <th>纯脂肪 (kg)</th>
                <th>去脂体重 (kg)</th>
                <th>BMI</th>
                <th>FFMI</th>
                <th>数据源</th>
              </tr>
            </thead>
            <tbody>
              {[...(data.series as BodyRecord[])]
                .reverse()
                .slice(0, 25)
                .map((r) => (
                  <tr key={r.day}>
                    <td className="tabular">{r.day}</td>
                    <td className="tabular" style={{ fontWeight: 600 }}>{r.weight_kg.toFixed(2)}</td>
                    <td className="tabular">{r.weight_ema7?.toFixed(2) ?? "--"}</td>
                    <td className="tabular">{r.body_fat_pct != null ? `${r.body_fat_pct.toFixed(1)}%` : "--"}</td>
                    <td className="tabular">{r.fat_mass_kg != null ? r.fat_mass_kg.toFixed(2) : "--"}</td>
                    <td className="tabular">{r.lean_mass_kg != null ? r.lean_mass_kg.toFixed(2) : "--"}</td>
                    <td className="tabular">{r.bmi?.toFixed(1) ?? "--"}</td>
                    <td className="tabular">{r.ffmi?.toFixed(2) ?? "--"}</td>
                    <td><span className="pill pill-neutral">{r.source}</span></td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </div>

      {showModal && (
        <div className="modal-backdrop" onClick={() => setShowModal(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div style={{ fontSize: 16, fontWeight: 700 }}>补录体重与体脂记录</div>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
              手动记录将立即参与 7 日/14 日平滑趋势重算，并在后续增量导入时持久保留。
            </div>
            <div className="field">
              <label>日期</label>
              <input className="input" type="date" value={formDay} onChange={(e) => setFormDay(e.target.value)} />
            </div>
            <div className="field">
              <label>体重 (kg)</label>
              <input
                className="input tabular"
                type="number"
                step="0.05"
                placeholder="例如 76.4"
                value={formWeight}
                onChange={(e) => setFormWeight(e.target.value)}
              />
            </div>
            <div className="field">
              <label>体脂率 (%) — 可选</label>
              <input
                className="input tabular"
                type="number"
                step="0.1"
                placeholder="例如 15.2"
                value={formFat}
                onChange={(e) => setFormFat(e.target.value)}
              />
            </div>
            {errMsg && <div style={{ fontSize: 12, color: "var(--accent-stress)" }}>{errMsg}</div>}
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button className="btn" onClick={() => setShowModal(false)}>取消</button>
              <button className="btn btn-primary" onClick={submitManual} disabled={saving}>
                {saving ? "保存并重算中..." : "保存记录"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
