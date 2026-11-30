/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        background: "var(--bg)",
        card:       "var(--bg-card)",
        primary:    "#9D8CFF",
        success:    "#10b981",
        warning:    "#f59e0b",
        danger:     "#ef4444",
      },
    },
  },
  plugins: [],
}
