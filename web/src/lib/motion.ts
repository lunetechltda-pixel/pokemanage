/** Quem pediu menos movimento no sistema vê as trocas na hora. */
export const prefersReducedMotion = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
