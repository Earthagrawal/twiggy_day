/** @type {import('tailwindcss').Config} */
export default {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        twiggy: {
          orange: "#FC8019",
          amber: "#FF9F43",
          dark: "#0F1115",
          card: "#171A21",
          border: "#262B36",
        },
      },
    },
  },
  plugins: [],
};
