// Breach-risk colour ramp for the map: one hue, light -> dark, validated with the dataviz script
// (--ordinal: monotone lightness, single hue, light end 2.41:1 on white). Kept free of Leaflet so it
// can be imported on the server (legend) without pulling in `window`.
export const RISK_STEPS = [
  { max: 0.7, color: "#6aabf1", label: "< 0.70" },
  { max: 0.85, color: "#338ced", label: "0.70–0.85" },
  { max: 0.95, color: "#1757ac", label: "0.85–0.95" },
  { max: 1.01, color: "#0e3d7e", label: "≥ 0.95" },
];
export const NO_OPEN = "#c7c7c7";

export function riskColor(r: number | null): string {
  if (r == null) return NO_OPEN;
  return (RISK_STEPS.find((s) => r < s.max) ?? RISK_STEPS[RISK_STEPS.length - 1]).color;
}
