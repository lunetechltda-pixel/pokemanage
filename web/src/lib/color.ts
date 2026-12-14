/** Cor digitada pelo usuário → "#rrggbb". Aceita #4A8B84, 4a8b84, #abc, rgb(74, 139, 132) e 74,139,132. */
export function parseColor(text: string): string | null {
  const t = text.trim().toLowerCase();
  const hex = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/.exec(t);
  if (hex) {
    const h = hex[1];
    return `#${h.length === 3 ? [...h].map((c) => c + c).join("") : h}`;
  }
  const rgb = /^(?:rgba?\s*\(\s*)?(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*(?:[,/]\s*[\d.]+%?\s*)?\)?$/.exec(t);
  if (!rgb) return null;
  const parts = rgb.slice(1, 4).map(Number);
  if (parts.some((n) => n > 255)) return null;
  return `#${parts.map((n) => n.toString(16).padStart(2, "0")).join("")}`;
}

/** As cores prontas do cartão. */
export const CARD_COLORS: { name: string; hex: string }[] = [
  { name: "Verde-água", hex: "#8fd3c7" },
  { name: "Lavanda", hex: "#b7a8e0" },
  { name: "Azul gelo", hex: "#a9d3ee" },
  { name: "Pêssego", hex: "#f5bfa0" },
  { name: "Menta", hex: "#a8e0b5" },
  { name: "Rosa seco", hex: "#d9a3a8" },
  { name: "Areia", hex: "#dcc9a0" },
  { name: "Grafite", hex: "#8a9296" },
];

const toHsl = (hex: string): [number, number, number] => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const d = max - min;
  if (!d) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1));
  const h = max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s, l];
};

const fromHsl = (h: number, s: number, l: number): string => {
  const a = s * Math.min(l, 1 - l);
  const f = (n: number) => {
    const k = (n + h / 30) % 12;
    return Math.round(255 * (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, "0");
  };
  return `#${f(0)}${f(8)}${f(4)}`;
};

/**
 * A cor que combina com a escolhida (vizinha no círculo de cores, 40 graus adiante), para destacar o Pokémon no cartão.
 * Sempre clara e com cor, para aparecer sobre o fundo escuro até quando a escolhida é cinza ou escura.
 */
export function secondaryColor(hex: string): string {
  const [h, s, l] = toHsl(hex.toLowerCase());
  return fromHsl((h + 40) % 360, Math.min(0.7, Math.max(0.45, s)), Math.min(0.78, Math.max(0.62, l)));
}

/** O cartão continua escuro; a cor entra como um banho leve no fundo e mais forte na borda. */
export const cardTint = (hex: string) => ({
  backgroundColor: `color-mix(in srgb, ${hex} 18%, #1d2224)`,
  borderColor: `color-mix(in srgb, ${hex} 65%, #2d3639)`,
});
