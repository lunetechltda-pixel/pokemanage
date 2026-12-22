/**
 * Arrastar com o botão esquerdo para rolar: a fileira de contas na horizontal e a área principal na vertical.
 * Só com mouse (no toque o navegador já rola). Até 5px continua sendo clique; passando disso é arrasto, e o clique
 * que o navegador gera ao soltar é engolido.
 */
const THRESHOLD = 5;
/** Onde arrastar na área principal tem outro sentido: controles, cartões de conta, linhas do tempo, mapas, janelas. */
const KEEP = "button,a,input,select,textarea,label,summary,article,canvas,[role=button],[role=tab],[role=radio],[role=switch],[role=slider],[role=dialog],[contenteditable],[draggable=true],[data-no-drag-scroll],.selectable,.touch-none,.cursor-grab,.cursor-pointer";

interface Drag {
  el: HTMLElement;
  horizontal: boolean;
  from: number;
  scroll: number;
  moved: boolean;
}

export function installDragScroll(doc: Document): () => void {
  let drag: Drag | null = null;
  let swallow = false;

  const down = (e: PointerEvent) => {
    swallow = false;
    drag = null;
    if (e.button !== 0 || e.pointerType !== "mouse") return;
    const target = e.target as Element | null;
    if (!target?.closest) return;
    const tabs = target.closest(".acc-tabs") as HTMLElement | null;
    if (tabs && tabs.scrollWidth > tabs.clientWidth) {
      drag = { el: tabs, horizontal: true, from: e.clientX, scroll: tabs.scrollLeft, moved: false };
      return;
    }
    const area = target.closest("#area-rolagem") as HTMLElement | null;
    if (area && area.scrollHeight > area.clientHeight && !target.closest(KEEP))
      drag = { el: area, horizontal: false, from: e.clientY, scroll: area.scrollTop, moved: false };
  };

  const end = () => {
    if (!drag) return;
    swallow = drag.moved;
    drag = null;
    doc.body.style.userSelect = "";
    doc.body.style.cursor = "";
  };

  const move = (e: PointerEvent) => {
    if (!drag) return;
    if (e.buttons === 0) return end(); // soltou fora da janela
    const delta = (drag.horizontal ? e.clientX : e.clientY) - drag.from;
    if (!drag.moved) {
      if (Math.abs(delta) <= THRESHOLD) return;
      drag.moved = true;
      doc.body.style.userSelect = "none";
      doc.body.style.cursor = "grabbing";
    }
    e.preventDefault();
    if (drag.horizontal) drag.el.scrollLeft = drag.scroll - delta;
    else drag.el.scrollTop = drag.scroll - delta;
  };

  const click = (e: MouseEvent) => {
    if (!swallow) return;
    swallow = false;
    e.preventDefault();
    e.stopPropagation();
  };

  const native = (e: Event) => {
    if (drag) e.preventDefault(); // sem isto o navegador "pega" o texto ou a imagem e o arrasto morre
  };

  const listeners: [string, (e: never) => void][] = [["pointerdown", down], ["pointermove", move], ["pointerup", end], ["pointercancel", end], ["click", click], ["dragstart", native]];
  for (const [type, fn] of listeners) doc.addEventListener(type, fn as EventListener, true);
  return () => {
    for (const [type, fn] of listeners) doc.removeEventListener(type, fn as EventListener, true);
  };
}
