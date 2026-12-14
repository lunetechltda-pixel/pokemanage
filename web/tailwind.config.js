/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      // Uma família só, limpa. `serif` e `mono` apontam para ela para nada fugir do padrão.
      fontFamily: {
        sans: ['"Inter"', '"Roboto"', "Arial", "sans-serif"],
        serif: ['"Inter"', '"Roboto"', "Arial", "sans-serif"],
        mono: ['"Inter"', '"Roboto"', "Arial", "sans-serif"],
      },
      borderRadius: { md: "0.5rem", lg: "0.75rem", xl: "1rem" },
      colors: {
        void: "#161a1c", // fundo da página
        surface: "#1d2224", // cartões
        tile: "#191e20", // blocos internos
        raised: "#262d30", // só o que dá para clicar ou editar
        fg: "#e6edec", // texto principal
        mute: "#93a3a1", // texto secundário
        edge: "#76b5ae", // verde-água: foco e ação principal
        line: "#2d3639", // bordas finas
        teal: { deep: "#2c5e5a", mid: "#4a8b84", soft: "#76b5ae" },
        poke: {
          red: "#d98080",
          blue: "#93b4d1",
          yellow: "#d9b26f",
          green: "#a3c99a", // verde pastel: online e ganhos
          gold: "#76b5ae", // nome antigo do acento, mantido pelos componentes
        },
      },
      keyframes: {
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
        pulseDot: { "0%,100%": { opacity: 1, transform: "scale(1)" }, "50%": { opacity: 0.5, transform: "scale(0.8)" } },
      },
      animation: {
        pulseDot: "pulseDot 1.8s ease-in-out infinite",
      },
    },
  },
};
