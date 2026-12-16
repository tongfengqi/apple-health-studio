import type { ReactNode } from "react";

interface MetricCardProps {
  label: string;
  value: string | number;
  unit?: string;
  badge?: string;
  badgeTone?: "teal" | "blue" | "rose" | "amber" | "emerald" | "neutral";
  footerLeft?: string;
  footerRight?: string;
  icon?: ReactNode;
  accentColor?: string;
}

export function MetricCard({
  label,
  value,
  unit,
  badge,
  badgeTone = "neutral",
  footerLeft,
  footerRight,
  icon,
  accentColor,
}: MetricCardProps) {
  return (
    <div className="kpi-card" style={accentColor ? { borderTop: `3px solid ${accentColor}` } : undefined}>
      <div className="kpi-top">
        <span className="kpi-label">
          {icon}
          {label}
        </span>
        {badge ? <span className={`pill pill-${badgeTone} tabular`}>{badge}</span> : null}
      </div>
      <div className="kpi-value-row">
        <span className="kpi-value tabular">{value}</span>
        {unit ? <span className="kpi-unit">{unit}</span> : null}
      </div>
      {(footerLeft || footerRight) && (
        <div className="kpi-footer">
          <span>{footerLeft}</span>
          <span className="tabular">{footerRight}</span>
        </div>
      )}
    </div>
  );
}
