interface Props {
  /** Mean OCR confidence 0-100, or null when there is none. */
  value: number | null;
}

const RADIUS = 44;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

/** A ring showing the OCR confidence as a percentage; an empty ring with "-" when there is no value. */
export function ConfidenceRing({ value }: Props) {
  const pct = value === null ? 0 : Math.min(100, Math.max(0, value));
  return (
    <svg
      className="ring"
      width="104"
      height="104"
      viewBox="0 0 104 104"
      role="img"
      aria-label={value === null ? "OCR confidence not available" : `OCR confidence ${value.toFixed(1)} percent`}
    >
      <circle className="ring-track" cx="52" cy="52" r={RADIUS} fill="none" strokeWidth="9" />
      {value !== null && (
        <circle
          className="ring-value"
          cx="52"
          cy="52"
          r={RADIUS}
          fill="none"
          strokeWidth="9"
          strokeLinecap="round"
          strokeDasharray={CIRCUMFERENCE}
          strokeDashoffset={CIRCUMFERENCE * (1 - pct / 100)}
          transform="rotate(-90 52 52)"
        />
      )}
      <text x="52" y="58" textAnchor="middle" className="ring-text">
        {value === null ? "-" : `${value.toFixed(1)}%`}
      </text>
    </svg>
  );
}
