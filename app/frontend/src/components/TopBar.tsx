import { Moon, Sun, Upload } from "lucide-react";
import type { NavTab, RangeKey } from "../types/health";

interface TopBarProps {
  activeTab: NavTab;
  range: RangeKey;
  onChangeRange: (r: RangeKey) => void;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onQuickSync: () => void;
}

const TAB_TITLES: Record<NavTab, string> = {
  overview: "总览",
  body: "体重与体成分",
  sleep: "睡眠",
  stress: "压力与恢复",
  radar: "环境与步态",
  fitness: "运动与心电",
  datahub: "数据同步",
};

const RANGES: Array<{ key: RangeKey; label: string }> = [
  { key: "30d", label: "30天" },
  { key: "90d", label: "90天" },
  { key: "1y", label: "1年" },
  { key: "all", label: "全部" },
];

export function TopBar({
  activeTab,
  range,
  onChangeRange,
  theme,
  onToggleTheme,
  onQuickSync,
}: TopBarProps) {
  return (
    <header className="topbar">
      <div className="topbar-left">
        <h1>{TAB_TITLES[activeTab]}</h1>
      </div>

      <div className="topbar-right">
        {activeTab !== "datahub" && (
          <div className="segmented" role="group" aria-label="时间范围">
            {RANGES.map((r) => (
              <button
                key={r.key}
                className={`seg-btn ${range === r.key ? "active" : ""}`}
                onClick={() => onChangeRange(r.key)}
              >
                {r.label}
              </button>
            ))}
          </div>
        )}

        <button className="btn" onClick={onQuickSync} title="导入 Apple Health 导出包">
          <Upload size={14} />
          同步
        </button>

        <button
          className="icon-btn"
          onClick={onToggleTheme}
          title={theme === "light" ? "深色模式" : "浅色模式"}
        >
          {theme === "light" ? <Moon size={16} /> : <Sun size={16} />}
        </button>
      </div>
    </header>
  );
}
