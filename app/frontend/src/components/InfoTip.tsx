import { HelpCircle } from "lucide-react";

interface InfoTipProps {
  text: string;
}

export function InfoTip({ text }: InfoTipProps) {
  return (
    <span className="info-tip" tabIndex={0} aria-label={text}>
      <HelpCircle size={13} strokeWidth={2} />
      <span className="info-tip-bubble">{text}</span>
    </span>
  );
}
