import {
  Activity,
  Database,
  Flame,
  LayoutDashboard,
  Moon,
  Radar,
  Scale,
  UploadCloud,
} from "lucide-react";
import type { NavTab } from "../types/health";

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  maxDay?: string;
  totalHrSamples?: number;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: any }> = [
  { id: "overview", label: "总览", icon: LayoutDashboard },
  { id: "body", label: "体重", icon: Scale },
  { id: "sleep", label: "睡眠", icon: Moon },
  { id: "stress", label: "压力", icon: Activity },
  { id: "radar", label: "环境与步态", icon: Radar },
  { id: "fitness", label: "运动与心电", icon: Flame },
  { id: "datahub", label: "数据同步", icon: Database },
];

export function Sidebar({ activeTab, onSelectTab, maxDay }: SidebarProps) {
  return (
    <aside className="sidebar">
      <div>
        <div className="brand">
          <div className="brand-mark">
            <Activity size={19} strokeWidth={2.4} />
          </div>
          <div>
            <div className="brand-title">脉迹 Vitalis</div>
            <div className="brand-sub">Health Studio</div>
          </div>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                className={`nav-item ${active ? "active" : ""}`}
                onClick={() => onSelectTab(item.id)}
              >
                <Icon size={17} className="nav-icon" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="sidebar-footer">
        <div className="sync-badge">
          <span>
            <span className="sync-dot" />
            已同步
          </span>
          <span className="tabular">{maxDay || "--"}</span>
        </div>
        <button
          className="btn"
          style={{ width: "100%", justifyContent: "center" }}
          onClick={() => onSelectTab("datahub")}
        >
          <UploadCloud size={14} />
          导入数据
        </button>
      </div>
    </aside>
  );
}
