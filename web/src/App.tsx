import { AnimatePresence, MotionConfig } from "framer-motion";
import { ArrowLeftRight, CalendarCheck, Crosshair, LayoutDashboard, Map as MapIcon, Maximize2, MessagesSquare, Minimize2, Package, Plus, Power, RotateCcw, Settings, SlidersHorizontal } from "lucide-react";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { AccountCard, type CardDrag, type CardMode } from "@/components/AccountCard";
import { ArbitrageView } from "@/components/ArbitrageView";
import { GlobalLossAlert } from "@/components/GlobalLossAlert";
import { PreyView } from "@/components/PreyView";
import { AtividadesView } from "@/components/AtividadesView";
import { ConnectionIndicator } from "@/components/ConnectionIndicator";
import { GlassNav } from "@/components/GlassNav";
import { ReconnectToasts } from "@/components/ReconnectToasts";
import { SlidePill } from "@/components/SlidePill";
import { InventoryView } from "@/components/InventoryView";
import { setAutoFit } from "@/lib/uiScale";
import { MapaView } from "@/components/MapaView";
import { AutomationTabs, AutomationView, useAutomationPage } from "@/components/AutomationView";
import { AddAccountFlow } from "@/components/AddAccountMenu";
import { SettingsView } from "@/components/SettingsView";
import { GlobalBar } from "@/components/GlobalBar";
import { TotalDrops } from "@/components/SessionDrops";
import { HuntAutopilot } from "@/components/HuntAutopilot";
import { CoreUpdate } from "@/components/CoreUpdate";
import { AllAccountSelectors } from "@/components/AccountSelectors";
import { ProxyFilter, useProxyFilter } from "@/components/ProxyFilter";
import { ALL, idsFor } from "@/lib/proxyFilter";
import { LogsBox } from "@/components/LogsBox";
import { UpdateBanner } from "@/components/UpdateCard";
import { usePendingUpdate } from "@/lib/pendingUpdate";
import { ChatDock, ChatPopoutHost, ChatView, CommunityColumn, CommunityStrip, useDockMode } from "@/components/Sidebars";
import { ConfirmDialog, TabBoundary } from "@/components/ui";
import { actions } from "@/lib/actions";
import { startChat, totalUnread, useChat } from "@/lib/chat";
import { CARD_STYLES, setCardStyle, useCardStyle } from "@/lib/cardStyle";
import { setAllCompact, useAllCompact } from "@/lib/cardPrefs";
import { useAccountIds } from "@/lib/telemetry";
import { desktopBridge } from "@/lib/desktop";
import { useCardOrder } from "@/lib/useCardOrder";

type Tab = "dashboard" | "automacao" | "atividades" | "prey" | "arbitragem" | "mapa" | "inventario" | "config" | "chat";
type TabDef = { id: Tab; label: string; Icon: typeof Package };
/** As abas principais, sempre no topo. */
const TABS: TabDef[] = [
  { id: "dashboard", label: "Dashboard", Icon: LayoutDashboard },
  { id: "automacao", label: "Automação", Icon: SlidersHorizontal },
  { id: "atividades", label: "Atividades", Icon: CalendarCheck },
  { id: "prey", label: "Prey", Icon: Crosshair },
  { id: "arbitragem", label: "Arbitragem", Icon: ArrowLeftRight },
  { id: "mapa", label: "Mapa", Icon: MapIcon },
  { id: "inventario", label: "Inventário", Icon: Package },
  { id: "config", label: "Configurações", Icon: Settings },
];
const MODES: { id: CardMode; label: string }[] = [
  { id: "resumo", label: "Resumo" },
  { id: "sessao", label: "Sessão" },
];

const TITLES: Record<Tab, string> = { dashboard: "Dashboard", automacao: "Automação", atividades: "Atividades", prey: "Prey", arbitragem: "Arbitragem (Ouro → Ouro)", mapa: "Mapa", inventario: "Inventário", config: "Configurações", chat: "Chat" };
/** Endereços das abas que mudaram de lugar. */
const OLD_LINKS: Record<string, string> = { perfis: "automacao", vendas: "automacao", rotas: "automacao", mercado: "automacao", passe: "automacao", pvp: "automacao", boss: "automacao", torre: "atividades" };
const readTab = (): Tab => {
  if (location.hash.startsWith("#automacao/venda/arbitragem")) return "arbitragem";   // a sub-aba virou aba própria
  const first = location.hash.slice(1).split("/")[0];
  const name = OLD_LINKS[first] ?? first;
  return name in TITLES ? (name as Tab) : "dashboard";
};

function UnreadBadge() {
  const u = totalUnread(useChat());
  if (u.n === 0) return null;
  return (
    <span className={`tnum absolute -right-2.5 -top-1.5 min-w-4 rounded-full px-1 text-center text-[10px] font-extrabold leading-4 text-void ${u.mention ? "bg-poke-red" : "bg-poke-gold"}`}>
      {u.n > 99 ? "99+" : u.n}
    </span>
  );
}

function MobileTabButton({ id, label, Icon, active, onGo, flag }: TabDef & { active: boolean; onGo: (t: Tab) => void; flag?: string }) {
  return (
    <button
      onClick={() => onGo(id)}
      aria-current={active ? "page" : undefined}
      className={`relative flex min-w-0 flex-col items-center gap-0.5 py-1.5 text-xs font-medium transition-colors ${active ? "bg-surface text-poke-gold" : "text-mute"}`}
    >
      <Icon className="size-5" aria-hidden />
      {flag && <span className="absolute right-[28%] top-1 size-2 rounded-full bg-poke-gold" role="img" aria-label={flag} title={flag} />}
      <span className="max-w-full truncate px-0.5 text-[11px]">{label}</span>
    </button>
  );
}

/** Com mouse o card arrasta direto; no celular (sem mouse) só depois de segurar, para o dedo continuar rolando a página. */
const useFinePointer = () => {
  const [fine, setFine] = useState(() => matchMedia("(pointer: fine)").matches);
  useEffect(() => {
    const m = matchMedia("(pointer: fine)");
    const on = () => setFine(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return fine;
};

/** Controles do Dashboard, no topo fixo: Resumo/Sessão e o modelo dos cartões à esquerda; à direita, Ultra Economia e
 *  adicionar conta. */
function DashboardControls({ mode, onMode, onAdd, onEco }: { mode: CardMode; onMode: (m: CardMode) => void; onAdd: () => void; onEco: () => void }) {
  const style = useCardStyle();
  return (
    <div className="flex flex-wrap items-center gap-2 sm:gap-3">
      <SlidePill label="O que os cartões mostram" options={MODES} value={mode} onChange={onMode} layout="flex gap-0.5 p-0.5" item="px-2.5 py-1 text-xs font-medium sm:py-1.5 sm:text-sm" />
      {/* Os modelos só mudam o Resumo. */}
      {mode === "resumo" && <SlidePill
        kind="radio"
        label="Modelo dos cartões"
        options={CARD_STYLES.map((s) => ({ id: s.id, label: s.label, title: s.desc }))}
        value={style}
        onChange={setCardStyle}
        layout="flex gap-0.5 p-0.5"
        item="px-2.5 py-1 text-xs font-medium sm:py-1.5 sm:text-sm"
      />}
      <div className="ml-auto flex flex-wrap items-center justify-end gap-2 sm:gap-3">
        <button type="button" className="btn" onClick={onEco} title="Para o painel e deixa só uma tela simples. O bot continua rodando por trás.">
          <Power className="size-4" aria-hidden />
          <span>Ultra Economia</span>
        </button>
        <button type="button" className="btn-primary" onClick={onAdd} title="Adicionar uma conta nova, no seu IP ou com proxy">
          <Plus className="size-4" aria-hidden />
          <span>Adicionar conta</span>
        </button>
      </div>
    </div>
  );
}

function CompactAllButton() {
  const compact = useAllCompact();
  return (
    <button type="button" aria-pressed={compact} className="btn ml-auto" data-active={compact} onClick={() => setAllCompact(!compact)} title="Mostrar todos os cartões em faixas compactas">
      {compact ? <Maximize2 className="size-4" aria-hidden /> : <Minimize2 className="size-4" aria-hidden />}
      <span>{compact ? "Expandir todos" : "Compactar todos"}</span>
    </button>
  );
}

function Dashboard({ mode, onReset }: { mode: CardMode; onReset: () => void }) {
  const ids = useAccountIds();
  const { order, breaks, swap } = useCardOrder(ids);
  const canDrag = useFinePointer();
  const last = useRef({ target: "", at: 0 });

  // Ao passar o card arrastado por cima de outro, os dois trocam de lugar (o outro anima para a vaga).
  const onDragOver = useCallback(
    (id: string, p: { x: number; y: number }) => {
      const hit = document
        .elementsFromPoint(p.x - window.scrollX, p.y - window.scrollY)
        .map((e) => e.closest<HTMLElement>("[data-card-id]"))
        .find((e) => e && e.dataset.cardId !== id);
      const target = hit?.dataset.cardId;
      if (!target) {
        last.current.target = ""; // saiu de cima de qualquer card: pode voltar a trocar com o mesmo
        return;
      }
      const now = performance.now();
      if (target === last.current.target || now - last.current.at < 320) return;
      last.current = { target, at: now };
      swap(id, target);
    },
    [swap],
  );
  const drag: CardDrag = { canDrag, onDragOver };
  const proxy = useProxyFilter(ids);
  const shown = idsFor(order, proxy.groups, proxy.value);

  return (
    <div className="space-y-3 sm:space-y-4">
      <TotalDrops
        action={
          mode === "sessao" && ids.length > 0 ? (
            <button type="button" className="btn rounded-full text-xs" onClick={onReset} title="Zerar o tempo, os drops, as capturas e os Shinies da sessão de todas as contas">
              <RotateCcw className="size-3.5" aria-hidden />
              <span>Zerar sessão</span>
            </button>
          ) : null
        }
      />
      {ids.length > 0 && (
        <div className="card flex flex-wrap items-end gap-x-6 gap-y-2 px-4 py-3">
          <p className="pb-2 text-sm font-semibold">Aplicar em todas as contas</p>
          {ids.length > 1 && (
            <div className="w-full sm:w-[30rem]">
              <AllAccountSelectors accIds={ids} />
            </div>
          )}
          <CompactAllButton />
        </div>
      )}
      <ProxyFilter groups={proxy.groups} value={proxy.value} onChange={proxy.select} total={ids.length} />
      {ids.length === 0 ? (
        <p className="card p-10 text-center text-mute">Aguardando as contas… Para adicionar uma, abra Configurações.</p>
      ) : (
        <div className="grid items-start justify-center gap-3 [grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),320px))]">
          {shown.map((id, i) => (
            <Fragment key={id}>
              {/* Linha inteira vazia: o próximo card desce para a linha de baixo. */}
              {proxy.value === ALL && i > 0 && breaks.includes(id) && <div aria-hidden className="-mt-3 h-0 [grid-column:1/-1]" />}
              <AccountCard id={id} mode={mode} index={i} drag={drag} />
            </Fragment>
          ))}
        </div>
      )}
      {ids.length > 0 && <LogsBox />}
      {/* Na visão Sessão o botão fica na barra de drops; nas outras, longe dos controles principais. */}
      {mode !== "sessao" && <div className="flex justify-end pt-6">
        <button type="button" aria-label="Zerar sessão" className="btn text-xs text-mute" onClick={onReset} title="Zerar o tempo, os itens e os Shinies da sessão de todas as contas">
          <RotateCcw className="size-3.5" aria-hidden />
          <span>Zerar sessão</span>
        </button>
      </div>}
    </div>
  );
}

/** Ultra Economia: o painel inteiro é descartado, e é isso que solta a memória (no app instalado, a janela toda). */
const startEco = () => {
  const app = desktopBridge()?.eco;
  if (app) void app.set(true, location.hash);
  else location.replace(`/eco.html${location.hash}`);
};

export default function App() {
  const [mode, setMode] = useState<CardMode>("resumo");
  const [tab, setTab] = useState<Tab>(readTab);
  const [resetOpen, setResetOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [resetBusy, setResetBusy] = useState(false);
  const [resetErr, setResetErr] = useState("");
  const doReset = async () => {
    setResetBusy(true);
    setResetErr("");
    try {
      await actions.resetSession();
      setResetOpen(false);
    } catch (e) {
      setResetErr(e instanceof Error ? e.message : "Não foi possível zerar a sessão.");
    } finally {
      setResetBusy(false);
    }
  };
  const [account, setAccount] = useState("all");
  const [autoPage, goAutoPage] = useAutomationPage();

  useEffect(() => {
    const on = () => setTab(readTab());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  // O chat começa a ouvir assim que o painel abre (para contar não lidas) e, fora do celular, vive na bandeja, não numa aba.
  const dock = useDockMode();
  const pendingUpdate = usePendingUpdate();
  useEffect(() => startChat(), []);
  useEffect(() => {
    if (tab === "chat" && dock !== "mobile") {
      location.hash = "";
      setTab("dashboard");
    }
  }, [tab, dock]);

  // Só a área de baixo rola; toda troca de aba começa no topo dela.
  const area = useRef<HTMLDivElement>(null);
  const toTop = () => area.current?.scrollTo({ top: 0 });
  useEffect(() => {
    toTop();      // em bloco: scrollTo devolve uma promessa no Chrome novo, e o React a chamaria como limpeza
  }, [tab, autoPage]);
  // A janela menor encolhe o conjunto todo (mesma estrutura, controles no mesmo lugar) em vez de esticar ou quebrar.
  // Vale em todas as telas: assim o topo e as abas têm a mesma altura e largura em qualquer uma delas.
  useEffect(() => {
    setAutoFit(true);
    return () => setAutoFit(false);
  }, []);

  const go = (t: Tab) => {
    location.hash = t === "dashboard" ? "" : t;
    setTab(t);
  };

  return (
    <MotionConfig reducedMotion="user">
      <HuntAutopilot />
      <div className="app-h flex flex-col overflow-hidden">
        {/* Topo fixo: menu, totais de todas as contas e os controles da aba. */}
        <header className="z-30 shrink-0 px-2 pt-[max(0.5rem,env(safe-area-inset-top))] sm:px-6">
          <div className="frame-w mx-auto w-full space-y-2">
            <div className="glass-bar flex items-center gap-2 overflow-x-clip py-1.5 pl-2 pr-2 sm:gap-3">
              <img src="/icon-192.png" alt="" aria-hidden className="size-8 shrink-0 rounded-full sm:size-9" />
              <h1 className="text-lg font-semibold sm:hidden">{TITLES[tab]}</h1>
              <nav className="hidden min-w-0 items-center sm:flex max-lg:overflow-x-auto max-lg:[scrollbar-width:none]">
                <GlassNav options={TABS} value={tab} onChange={go} flagged={pendingUpdate ? { config: `Atualização pendente: v${pendingUpdate}` } : undefined} />
              </nav>
              <div className="ml-auto flex shrink-0 items-center gap-2">
                <CoreUpdate />
                <ConnectionIndicator />
              </div>
            </div>
            <GlobalBar />
            {tab === "dashboard" && <DashboardControls mode={mode} onMode={setMode} onAdd={() => setAddOpen(true)} onEco={startEco} />}
            {tab === "automacao" && <AutomationTabs page={autoPage} go={goAutoPage} />}
          </div>
        </header>

        <AnimatePresence>{addOpen && <AddAccountFlow onClose={() => setAddOpen(false)} />}</AnimatePresence>

        <ConfirmDialog
          open={resetOpen}
          title="Zerar a sessão das contas?"
          busy={resetBusy}
          busyLabel="Zerando…"
          danger={false}
          confirmLabel="Zerar sessão"
          onCancel={() => !resetBusy && setResetOpen(false)}
          onConfirm={() => void doReset()}
          message={
            <>
              O <b className="text-fg">tempo da sessão</b>, os <b className="text-fg">drops, as capturas e os Shinies</b> contados de todas as contas voltam a zero. Seu inventário, as hunts, a Prey, a Torre e o Top Catch continuam como estão.
              {resetErr && <div className="mt-2 text-poke-red">{resetErr}</div>}
            </>
          }
        />

        <div className="min-h-0 flex-1 px-2 py-2 sm:px-6 sm:py-3">
          {/* A trilha dá a largura e é a âncora das colunas laterais (Comunidade à esquerda, Chat à direita). */}
          <div className="frame-w relative mx-auto h-full w-full">
            {dock === "wide" && <CommunityColumn />}
            {dock === "wide" && <ChatDock mode="wide" />}
            <main ref={area} id="area-rolagem" aria-label={TITLES[tab]} className="h-full overflow-y-auto overflow-x-hidden rounded-2xl border border-line bg-surface/30 p-2 sm:p-4">
              <UpdateBanner />
              {/* Troca imediata: a chave desmonta a aba anterior na hora (nada de esperar animação de saída). */}
              <div key={tab} className="screen-in">
                <TabBoundary>{tab === "dashboard" ? <Dashboard mode={mode} onReset={() => setResetOpen(true)} /> : tab === "automacao" ? <AutomationView page={autoPage} /> : tab === "atividades" ? <AtividadesView /> : tab === "prey" ? <PreyView /> : tab === "arbitragem" ? <ArbitrageView /> : tab === "inventario" ? <InventoryView account={account} onAccount={setAccount} /> : tab === "mapa" ? <MapaView /> : tab === "chat" ? <ChatView /> : <SettingsView />}</TabBoundary>
              </div>
              {dock !== "wide" && tab === "dashboard" && <CommunityStrip className="mt-4" />}
            </main>
          </div>
        </div>
        {dock === "drawer" && <ChatDock mode="drawer" />}
        <ChatPopoutHost />
        <ReconnectToasts />
        <GlobalLossAlert />

        <nav aria-label="Navegação" className="z-40 grid shrink-0 grid-cols-9 border-t border-line bg-void pb-[env(safe-area-inset-bottom)] sm:hidden">
          {TABS.map((d) => (
            <MobileTabButton key={d.id} {...d} label={d.id === "config" ? "Ajustes" : d.label} active={tab === d.id} onGo={go} flag={d.id === "config" && pendingUpdate ? `Atualização pendente: v${pendingUpdate}` : undefined} />
          ))}
          <span className="relative grid">
            <MobileTabButton id="chat" label="Chat" Icon={MessagesSquare} active={tab === "chat"} onGo={go} />
            <span className="pointer-events-none absolute left-1/2 top-2"><UnreadBadge /></span>
          </span>
        </nav>
      </div>
    </MotionConfig>
  );
}
