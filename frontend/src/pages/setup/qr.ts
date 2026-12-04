/* A QR code from the server's rows of "1" (dark) and "0" (agentco/qr.py): black on white in either theme, with the
   quiet zone of 4 modules that scanners need. One SVG path, numbers only. */

export function qrPath(rows: string[]): { size: number; d: string } {
  const quiet = 4;
  let d = "";
  rows.forEach((row, y) => {
    for (let x = 0; x < row.length;) {
      if (row[x] !== "1") {
        x += 1;
        continue;
      }
      const start = x;
      while (x < row.length && row[x] === "1") x += 1;
      d += `M${start + quiet} ${y + quiet}h${x - start}v1h-${x - start}z`;
    }
  });
  return { size: rows.length + quiet * 2, d };
}
