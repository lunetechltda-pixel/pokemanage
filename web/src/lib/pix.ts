/**
 * Pix "copia e cola" estático (padrão EMV do Banco Central, BR Code), sem valor: quem paga digita o quanto quiser.
 * Tudo é calculado aqui, no aparelho de quem abre o painel; nada sai para a internet.
 */
import QRCode from "qrcode";

/** Chave aleatória (EVP) de quem mantém o PokeIdle Manager. */
export const PIX_KEY = "c4112783-7a2f-4e8f-bcdf-ed1f994a6c96";
export const PIX_NAME = "PokeIdle Manager";
export const PIX_CITY = "BRASIL";
export const SUPPORT_TEXT = "Se te ajudei a farmar uma geminha faz a boa pra tia e me adianta uma coquinha gelada!!";

/** Um campo EMV: identificador de 2 dígitos, tamanho de 2 dígitos e o valor. */
const field = (id: string, value: string) => `${id}${String(value.length).padStart(2, "0")}${value}`;

/** CRC16/CCITT-FALSE (polinômio 0x1021, início 0xFFFF), em 4 letras maiúsculas, como o BR Code exige. */
export function crc16(text: string): string {
  let crc = 0xffff;
  for (let i = 0; i < text.length; i++) {
    crc ^= text.charCodeAt(i) << 8;
    for (let b = 0; b < 8; b++) crc = crc & 0x8000 ? ((crc << 1) ^ 0x1021) & 0xffff : (crc << 1) & 0xffff;
  }
  return crc.toString(16).toUpperCase().padStart(4, "0");
}

/** O texto do Pix para a chave dada, sem valor fixo. */
export function pixPayload(key: string = PIX_KEY, name: string = PIX_NAME, city: string = PIX_CITY): string {
  const body =
    field("00", "01") +
    field("01", "11") + // 11 = pode ser usado várias vezes
    field("26", field("00", "br.gov.bcb.pix") + field("01", key)) +
    field("52", "0000") +
    field("53", "986") + // real
    field("58", "BR") +
    field("59", name.slice(0, 25)) +
    field("60", city.slice(0, 15)) +
    field("62", field("05", "***")) +
    "6304";
  return body + crc16(body);
}

/** O QR como linhas de quadradinhos (true = escuro), com a margem de 4 que a leitura pede. */
export function qrMatrix(text: string): boolean[][] {
  const qr = QRCode.create(text, { errorCorrectionLevel: "M" });
  const n = qr.modules.size;
  const quiet = 4;
  const size = n + quiet * 2;
  const rows: boolean[][] = [];
  for (let y = 0; y < size; y++) {
    const row: boolean[] = [];
    for (let x = 0; x < size; x++) {
      const yy = y - quiet;
      const xx = x - quiet;
      row.push(yy >= 0 && xx >= 0 && yy < n && xx < n && qr.modules.get(yy, xx) === 1);
    }
    rows.push(row);
  }
  return rows;
}
