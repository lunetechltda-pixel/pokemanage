declare module "qrcode" {
  interface BitMatrix {
    size: number;
    get(row: number, col: number): number;
  }
  interface QRCodeData {
    modules: BitMatrix;
  }
  const QRCode: {
    create(text: string, options?: { errorCorrectionLevel?: "L" | "M" | "Q" | "H" }): QRCodeData;
  };
  export default QRCode;
}
