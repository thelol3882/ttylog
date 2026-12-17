import QRCode from "qrcode";

/**
 * Renders a scannable QR code using Unicode half-block characters (`▀`, `▄`, `█`, ` `)
 * so each terminal row encodes two QR module rows cleanly without distortion.
 */
export function renderQrAnsi(value: string): string[] {
  const qr = QRCode.create(value, { errorCorrectionLevel: "M" });
  const size = qr.modules.size;
  const data = qr.modules.data;
  const margin = 2;
  const total = size + margin * 2;

  const isDark = (r: number, c: number): boolean => {
    const mr = r - margin;
    const mc = c - margin;
    if (mr < 0 || mc < 0 || mr >= size || mc >= size) return false;
    return Boolean(data[mr * size + mc]);
  };

  // White modules rendered as solid blocks so dark-background terminals invert cleanly for scanners.
  const lines: string[] = [];
  for (let r = 0; r < total; r += 2) {
    let row = "  \x1b[97m";
    for (let c = 0; c < total; c++) {
      const topWhite = !isDark(r, c);
      const botWhite = r + 1 < total ? !isDark(r + 1, c) : true;
      if (topWhite && botWhite) row += "█";
      else if (topWhite && !botWhite) row += "▀";
      else if (!topWhite && botWhite) row += "▄";
      else row += " ";
    }
    row += "\x1b[0m";
    lines.push(row);
  }
  return lines;
}
