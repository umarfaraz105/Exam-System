/** Colours/fonts come from CSS variables in src/theme/tokens.css so the theme is swapped in ONE file. */
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    screens: {
      xs:  "375px",
      sm:  "640px",
      md:  "768px",
      lg:  "1024px",
      xl:  "1280px",
      "2xl": "1536px",
    },
    extend: {
      colors: {
        brand: { DEFAULT: v("brand"), dark: v("brand-dark"), light: v("brand-light"), contrast: v("brand-contrast"), deep: v("brand-deep") },
        student: { accent: v("student-accent"), surface: v("student-surface"), header: v("student-header") },
        accent: v("accent"),
        surface: { DEFAULT: v("surface"), alt: v("surface-alt") },
        page: v("page"),
        ink: { DEFAULT: v("ink"), muted: v("ink-muted") },
        charcoal: v("charcoal"),
        line: v("line"),
        ok: v("ok"), warn: v("warn"), danger: v("danger"), info: v("info"),
        tint: { 1: v("tint-1"), 2: v("tint-2"), 3: v("tint-3"), 4: v("tint-4"), 5: v("tint-5"), 6: v("tint-6"), hv: v("hall-visit") },
      },
      fontFamily: { sans: "var(--font-sans)" },
      backgroundImage: {
        "brand-gradient": "linear-gradient(135deg, rgb(var(--brand-dark)) 0%, rgb(var(--brand)) 100%)",
        "student-gradient": "linear-gradient(135deg, rgb(var(--student-header)) 0%, rgb(var(--student-accent)) 100%)",
      },
      boxShadow: { card: "var(--shadow-card)", lift: "var(--shadow-lift)", pop: "var(--shadow-pop)" },
      borderRadius: { card: "var(--radius-card)" },
      fontSize: { label: ["0.6875rem", { lineHeight: "1rem", letterSpacing: "0.12em" }] },
    },
  },
  plugins: [],
};
