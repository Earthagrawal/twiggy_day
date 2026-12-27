/** @type {import('tailwindcss').Config} */
export default {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"DM Sans Variable"', 'system-ui', 'sans-serif'],
        display: ['"Fraunces Variable"', 'Georgia', 'serif'],
      },
      colors: {
        twiggy: {
          ink: "#29251f",
          muted: "#736d64",
          line: "#e7e2d9",
          cream: "#faf8f3",
          orange: "#d33d1b",
          peach: "#fff0e8",
        },
      },
    },
  },
  plugins: [],
};
