import { Power } from "lucide-react";
import { useEffect, useRef } from "react";

/** Ultra Economia: no lugar do painel, só esta tela parada. Nada aqui se mexe ou consulta o servidor; o bot segue
 *  rodando por trás (caça, Prey, horários e registros da sessão). */
export function EcoScreen({ onBack }: { onBack: () => void }) {
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => button.current?.focus(), []);
  return (
    <main aria-label="Ultra Economia" className="app-h flex flex-col items-center justify-center gap-6 bg-gradient-to-br from-[#04140e] via-[#0b3b29] to-[#1d7a52] px-6 text-center">
      <Power className="size-14 text-[#9fe8c3]" aria-hidden />
      <div className="max-w-md space-y-2">
        <h1 className="text-2xl font-extrabold text-[#e9fff3]">Ultra Economia ligada</h1>
        <p className="text-base text-[#bfeed4]">O painel está parado para poupar memória e bateria. O bot continua trabalhando por trás.</p>
      </div>
      <button
        ref={button}
        type="button"
        onClick={onBack}
        className="min-h-14 rounded-2xl bg-[#e9fff3] px-10 text-lg font-extrabold text-[#06301f] shadow-lg transition-colors hover:bg-white focus-visible:outline focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-[#9fe8c3]"
      >
        Voltar ao normal
      </button>
    </main>
  );
}
