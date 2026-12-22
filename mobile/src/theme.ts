/**
 * Maestro palette mapped to Material Design 3 dark color roles.
 * Brand steps (dark → light): #33415C · #5C677D · #7D8597 · #979DAC
 * @see https://m3.material.io/styles/color/roles
 */
const n10 = "#33415C"; // darkest — background / surface
const n20 = "#5C677D"; // surface container
const n30 = "#7D8597"; // outline / secondary container
const n40 = "#979DAC"; // primary (high-emphasis on dark) + on-surface-variant

export const colors = {
  // Raw brand steps
  twilight: n10,
  blueSlate: n20,
  slateGrey: n30,
  lavenderGrey: n40,

  // Material roles
  background: n10,
  surface: n10,
  surfaceContainer: n20,
  surfaceContainerHigh: n30,
  outline: n30,
  outlineVariant: n20,
  primary: n40,
  onPrimary: n10,
  secondary: n30,
  onSecondary: n10,
  onSurface: "#F8FAFC",
  onSurfaceVariant: n40,
  inverseSurface: "#FFFFFF",
  inverseOnSurface: n10,

  // App aliases used across screens
  bg: n10,
  panel: n20,
  panelSoft: n10,
  line: n30,
  text: "#F8FAFC",
  muted: n40,
  accent: n40,
  accentDark: n30,
  onAccent: n10,
  // Semantic mapped to palette only (no green / amber / red accents)
  danger: n30,
  warn: n30,
  good: n40,

  // Legacy aliases
  smartBlue: n40,
  sapphire: n30,
  regalNavy: n20,
  prussian: n20,
  prussian2: n10,
  prussian3: n10,
};
