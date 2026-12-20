/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        // Paytm-inspired palette: deep navy for structure and text, cyan as the accent. Cyan is never used behind white text.
        brand: { DEFAULT: "#002E6E", dark: "#00214D", mid: "#0A4A9E" },
        cyan: { DEFAULT: "#00BAF2", soft: "#E3F7FE", deep: "#0087B5" },
        paper: "#F3F8FD", ink: "#00214D", muted: "#4A5D7C", rule: "#D3E0EF",
        action: { DEFAULT: "#00BAF2", dark: "#0A5FA8", soft: "#E3F7FE" },
        short: { DEFAULT: "#B3261E", soft: "#FCE9E7" },
        ok: { DEFAULT: "#14724A", soft: "#E2F3EA" },
        sim: { DEFAULT: "#8A4F00", soft: "#FFF1D6" },
      },
      fontFamily: {
        display: ['"Bricolage Grotesque"', "system-ui", "sans-serif"],
        sans: ['"Public Sans"', "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};
