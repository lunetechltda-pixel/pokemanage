import { Palette } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import { Popover } from "@/components/Popover";
import { setCardColor, useCardColor } from "@/lib/cardPrefs";
import { CARD_COLORS, parseColor } from "@/lib/color";
import { justDragged } from "@/lib/useCardOrder";

/** Escolhe a cor do cartão: oito pastéis prontos ou um código HEX/RGB colado. */
export function CardColorButton({ id, nick }: { id: string; nick: string }) {
  const color = useCardColor(id);
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [bad, setBad] = useState(false);
  const close = useCallback(() => setOpen(false), []);

  const applyText = () => {
    const hex = parseColor(text);
    setBad(!hex);
    if (hex) setCardColor(id, hex);
  };

  return (
    <>
      <button
        ref={anchor}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Cor do cartão de ${nick}`}
        title="Cor do cartão"
        onClick={() => {
          if (justDragged()) return;
          setText(color ?? "");
          setBad(false);
          setOpen(!open);
        }}
        className="icon-btn"
      >
        <Palette className="size-4" style={color ? { color } : undefined} aria-hidden />
      </button>
      {open && (
        <Popover anchor={anchor} label="Cor do cartão" onClose={close}>
          <div className="w-60 p-1">
            <div className="grid grid-cols-4 gap-2">
              {CARD_COLORS.map((c) => (
                <button
                  key={c.hex}
                  type="button"
                  aria-label={c.name}
                  aria-pressed={color === c.hex}
                  title={c.name}
                  onClick={() => {
                    setCardColor(id, c.hex);
                    setText(c.hex);
                    setBad(false);
                  }}
                  className={`h-10 rounded-xl border-2 ${color === c.hex ? "border-fg" : "border-transparent"}`}
                  style={{ backgroundColor: c.hex }}
                />
              ))}
            </div>
            <form
              className="mt-3 flex gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                applyText();
              }}
            >
              <input aria-label="Código da cor (HEX ou RGB)" className="field !h-9 min-w-0 flex-1" placeholder="#4A8B84 ou rgb(…)" value={text} onChange={(e) => setText(e.target.value)} />
              <button type="submit" className="btn !h-9">Usar</button>
            </form>
            {bad && <p role="alert" className="mt-1.5 text-xs text-poke-red">Não reconheci. Exemplos: #4A8B84 ou rgb(74, 139, 132).</p>}
            <button
              type="button"
              className="btn mt-2 w-full"
              onClick={() => {
                setCardColor(id, null);
                setText("");
                setBad(false);
              }}
            >
              Sem cor
            </button>
          </div>
        </Popover>
      )}
    </>
  );
}
