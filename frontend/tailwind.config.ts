import type { Config } from "tailwindcss";

/**
 * Colors come from CSS variables in src/styles/tokens.css, so light/dark mode
 * is a single class switch on <html>. Palette is taken from the SIU crest:
 * navy "U", green "S", sky "I", sunflower.
 */
const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bg: token("bg"),
        surface: token("surface"),
        sunken: token("sunken"),
        ink: token("ink"),
        muted: token("muted"),
        line: token("line"),
        brand: {
          navy: token("navy"),
          green: token("green"),
          sky: token("sky"),
          sun: token("sun"),
        },
        soft: {
          green: token("green-soft"),
          sky: token("sky-soft"),
          sun: token("sun-soft"),
        },
        side: { DEFAULT: token("side"), ink: token("side-ink"), muted: token("side-muted") },
        danger: token("danger"),
      },
      fontFamily: {
        display: ['"Bricolage Grotesque"', '"Segoe UI"', "system-ui", "sans-serif"],
        sans: ['"Hind Siliguri"', '"Noto Sans Bengali"', '"Segoe UI"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "Consolas", "monospace"],
      },
      borderRadius: { card: "10px" },
      boxShadow: { window: "0 18px 50px -24px rgb(14 35 65 / 0.35)" },
    },
  },
  plugins: [],
} satisfies Config;
