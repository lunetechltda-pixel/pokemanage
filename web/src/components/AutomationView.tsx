import { useEffect, useState } from "react";
import { AccountExtras } from "@/components/AccountExtras";
import { ActivitiesView } from "@/components/ActivitiesView";
import { BossView } from "@/components/BossView";
import { CaptureEditorView } from "@/components/CaptureEditorView";
import { MarketView } from "@/components/market/MarketView";
import { PassView } from "@/components/PassView";
import { ProfilesView } from "@/components/ProfilesView";
import { PvpView } from "@/components/PvpView";
import { SalesView } from "@/components/SalesView";
import { SlidePill } from "@/components/SlidePill";

type Group = "hunt" | "mercado" | "atividades";
/** Cada perfil e os painéis do mesmo assunto. A primeira página de cada grupo é a dos perfis. */
const GROUPS: { id: Group; label: string; short: string; pages: { path: string; label: string }[] }[] = [
  { id: "hunt", label: "Hunt & Sobrevivência", short: "Hunt", pages: [{ path: "automacao", label: "Perfis" }, { path: "automacao/captura", label: "Captura e avisos" }] },
  {
    id: "mercado",
    label: "Mercado & Vendas",
    short: "Mercado",
    pages: [
      { path: "automacao/venda", label: "Perfis de venda" },
      { path: "automacao/venda/market", label: "Market: comprar e acompanhar" },
    ],
  },
  {
    id: "atividades",
    label: "Atividades & Eventos",
    short: "Atividades",
    pages: [
      { path: "automacao/atividades", label: "Perfis" },
      { path: "automacao/atividades/boss", label: "Bosses e Raid" },
      { path: "automacao/atividades/passe", label: "Passe de batalha" },
      { path: "automacao/atividades/pvp", label: "PvP" },
    ],
  },
];

const PAGES = GROUPS.flatMap((g) => g.pages.map((p) => p.path));
/** Endereços de antes, quando cada painel tinha a própria aba. */
const OLD: Record<string, string> = {
  perfis: "automacao",
  rotas: "automacao",
  vendas: "automacao/venda",
  mercado: "automacao/venda/market",
  boss: "automacao/atividades/boss",
  passe: "automacao/atividades/passe",
  pvp: "automacao/atividades/pvp",
};

function readPage(): string {
  const hash = location.hash.slice(1);
  const path = OLD[hash] ?? hash;
  return PAGES.includes(path) ? path : "automacao";
}

function Page({ path }: { path: string }) {
  switch (path) {
    case "automacao/captura": return <CaptureEditorView />;
    case "automacao/venda": return <SalesView />;
    case "automacao/venda/market": return <MarketView />;
    case "automacao/atividades": return <ActivitiesView />;
    case "automacao/atividades/boss": return <BossView />;
    case "automacao/atividades/passe": return <PassView />;
    case "automacao/atividades/pvp": return <PvpView />;
    default:
      return (
        <div className="space-y-4">
          <ProfilesView />
          <AccountExtras />
        </div>
      );
  }
}

/** A página aberta dentro de Automação (fica no endereço, depois do #). */
export function useAutomationPage(): [string, (path: string) => void] {
  const [page, setPage] = useState(readPage);
  useEffect(() => {
    const on = () => setPage(readPage());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = (path: string) => {
    location.hash = path;
    setPage(path);
  };
  return [page, go];
}

/** As sub-abas, no topo fixo do app: só o conteúdo abaixo delas rola. */
export function AutomationTabs({ page, go }: { page: string; go: (path: string) => void }) {
  const group = GROUPS.find((g) => g.pages.some((p) => p.path === page)) ?? GROUPS[0];
  return (
    <div className="space-y-2">
      <SlidePill
        label="Tipo de perfil"
        options={GROUPS.map((g) => ({
          id: g.id,
          name: g.label,
          label: (
            <>
              <span className="sm:hidden">{g.short}</span>
              <span className="hidden sm:inline">{g.label}</span>
            </>
          ),
        }))}
        value={group.id}
        onChange={(id) => go(GROUPS.find((g) => g.id === id)!.pages[0].path)}
        layout="grid grid-cols-3 gap-1 p-1"
        item="truncate px-2 py-1.5 text-xs font-semibold sm:py-2 sm:text-sm"
      />
      {group.pages.length > 1 && (
        <nav aria-label={group.label} className="flex gap-1.5 overflow-x-auto">
          {group.pages.map((p) => (
            <button
              key={p.path}
              type="button"
              aria-current={p.path === page ? "page" : undefined}
              onClick={() => go(p.path)}
              className={`shrink-0 rounded-full border px-3.5 py-1 text-xs font-medium sm:text-sm ${p.path === page ? "border-edge bg-edge/10 text-poke-gold" : "border-line text-mute hover:text-fg"}`}
            >
              {p.label}
            </button>
          ))}
        </nav>
      )}
    </div>
  );
}

/** Aba "Automação": três tipos de perfil, e dentro de cada um os painéis do mesmo assunto. */
export function AutomationView({ page }: { page: string }) {
  return (
    // A chave desmonta a página anterior na hora: a sub-aba escolhida é sempre a que aparece.
    <div key={page} className="screen-in">
      <Page path={page} />
    </div>
  );
}
