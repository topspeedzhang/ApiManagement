import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        vault: {
          bg: "#f8f7f5",           // warm off-white canvas
          surface: "#ffffff",      // pure white — cards / sidebar
          border: "#e5e7eb",       // Cohere border-light
          hairline: "#d9d9dd",     // Cohere hairline — thinner rules
          accent: "#1863dc",       // Cohere action-blue — nav, links, focus
          "accent-hover": "#1050b8",
          primary: "#17171c",      // Cohere near-black — primary CTA background
          stone: "#eeece7",        // Cohere soft-stone — secondary surfaces
          "deep-green": "#003c33", // Cohere deep-green — product bands
          text: "#212121",         // Cohere ink — default body text
          muted: "#93939f",        // Cohere muted slate — metadata / de-emphasized
          danger: "#b30000",       // Cohere error red
          success: "#16a34a",      // keep green
          warning: "#d97706",      // keep amber
          coral: "#ff7759",        // Cohere coral — tags / chips
        },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "Arial", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      borderRadius: {
        pill: "32px",
        "cohere-card": "8px",
        "cohere-lg": "22px",
      },
    },
  },
  plugins: [],
} satisfies Config;
