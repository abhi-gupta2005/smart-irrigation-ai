import type { Config } from "tailwindcss";

// Design tokens: agricultural green accent on neutral surfaces.
// Chart colours live in src/components/charts.tsx (a validated categorical palette, not the brand green).
const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eff8f2", 100: "#d9eee0", 200: "#b5dcc3", 300: "#86c49f", 400: "#52a777",
          500: "#2f8d5b", 600: "#1f7a4d", 700: "#19623f", 800: "#164e34", 900: "#12402c",
        },
        surface: { DEFAULT: "#ffffff", page: "#f6f6f3", muted: "#f1f0ec" },
        ink: { DEFAULT: "#16181a", secondary: "#52514e", muted: "#7b7a75" },
        line: { DEFAULT: "#e6e5e0", strong: "#d3d2cb" },
        status: { good: "#0ca30c", warning: "#b97a00", serious: "#c8532a", critical: "#d03b3b" },
      },
      fontFamily: {
        sans: ["ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica Neue", "Arial",
          "Noto Sans", "sans-serif"],
      },
      boxShadow: { card: "0 1px 2px rgba(22,24,26,0.04), 0 1px 1px rgba(22,24,26,0.03)" },
    },
  },
  plugins: [],
};

export default config;
