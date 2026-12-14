/** Créditos exigidos pela licença do projeto de origem (AGPL-3.0). */
export function AboutSection() {
  return (
    <section className="card space-y-2 p-3 sm:p-4" aria-label="Sobre e créditos">
      <h2 className="text-base font-extrabold">Sobre e créditos</h2>
      <p className="text-xs text-mute">
        Este painel é baseado no projeto de código aberto{" "}
        <a className="font-bold text-poke-gold underline" href="https://github.com/DiuleJR/pokeidle-manager-online" target="_blank" rel="noreferrer">
          pokeidle-manager-online
        </a>
        , de DiuleJR, distribuído sob a licença GNU AGPL-3.0. Esta versão tem modificações; o código-fonte das modificações está disponível a quem recebe o programa.
      </p>
    </section>
  );
}
