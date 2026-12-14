import { useEffect, useState } from "react";
import { admin } from "@/lib/admin";
import { useHuntCatalog } from "@/lib/actions";

/** "Começar a upar em": hunt escolhida ao conectar. Conta que já está caçando continua onde está. */
export function StartHuntBox({ accId }: { accId: string }) {
  const numId = Number(accId.replace(/\D/g, ""));
  const { data: cat } = useHuntCatalog(accId);
  const hunts = [...(cat?.hunts ?? [])].sort((a, b) => a.nivel - b.nivel);
  const [saved, setSaved] = useState<string | null>(null); // null = ainda não carregou
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    admin
      .accounts()
      .then((r) => setSaved(r.accounts.find((a) => a.numericId === numId)?.options.hunt_slug ?? ""))
      .catch(() => undefined);
  }, [numId]);

  if (saved === null) return null;

  const change = async (slug: string) => {
    setMsg(null);
    try {
      const r = await admin.patch(numId, { options: { hunt_slug: slug } });
      setSaved(r.account.options.hunt_slug ?? "");
      setMsg({ ok: true, text: slug ? "Salvo. A conta reconecta por alguns segundos." : "Removido." });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Não consegui salvar." });
    }
  };

  return (
    <div className="space-y-1.5">
      <h3 className="text-sm font-extrabold uppercase tracking-wide">Começar a upar em</h3>
      <select
        aria-label="Hunt ao conectar"
        value={saved}
        onChange={(e) => void change(e.target.value)}
        className="w-full rounded-lg border border-line bg-tile px-2 py-1.5 text-sm text-fg outline-none focus:border-poke-gold"
      >
        <option value="">Nenhuma (não escolher hunt)</option>
        {saved && !hunts.some((h) => h.slug === saved) && <option value={saved}>{saved}</option>}
        {hunts.map((h) => (
          <option key={h.slug} value={h.slug}>
            {h.nome} (nv {h.nivel})
          </option>
        ))}
      </select>
      <p className="text-xs text-mute">Vale ao conectar, se a conta estiver parada no Center. Conta que já está caçando continua onde está.</p>
      {msg && (
        <p role="status" className={`text-xs font-bold ${msg.ok ? "text-poke-green" : "text-poke-red"}`}>
          {msg.text}
        </p>
      )}
    </div>
  );
}
