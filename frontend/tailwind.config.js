/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: {
          950: "#071324",
          900: "#0B1D36",
          800: "#122B4D",
          700: "#1C3D6B",
        },
        clinical: {
          50: "#F8FAFC",
          100: "#F1F5F9",
          200: "#E2E8F0",
        },
      },
    },
  },
  plugins: [],
};
