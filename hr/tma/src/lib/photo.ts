// The selfie of a mark, made small on the phone before it is sent (owner 21.11): at most MAX_SIDE px on the long side,
// JPEG. Read through a data: URL and an <img> (the page's CSP allows data: images, not blob:); the browser turns the
// picture by its EXIF orientation when it draws it (every engine Telegram uses since 2020), so the selfie stands up.
//
// Why <input type="file" accept="image/*" capture="user"> and not getUserMedia: inside Telegram's WebView the camera
// stream needs the client app to pass a permission prompt through, which iOS clients do inconsistently and older Android
// clients not at all; a file input with `capture` opens the system camera (front, by the hint) on both, and on Telegram
// Desktop falls back to a file picker. The server decides only that a JPEG came; `takenRecently` refuses an old picture
// chosen from the gallery where the phone tells the file's time.

const MAX_SIDE = 1280;
const QUALITY = 0.82;
const FRESH_MS = 15 * 60 * 1000;

export class PhotoError extends Error {}

function readAsDataUrl(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => (typeof reader.result === "string" ? resolve(reader.result) : reject(new PhotoError("read")));
    reader.onerror = () => reject(new PhotoError("read"));
    reader.readAsDataURL(file);
  });
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new PhotoError("decode"));
    img.src = src;
  });
}

/** False when the phone says the file was made more than 15 minutes ago (a gallery picture, not a selfie now). */
export function takenRecently(file: File, now = Date.now()): boolean {
  return !file.lastModified || now - file.lastModified <= FRESH_MS;
}

/** The picture as a JPEG data: URL, its long side at most MAX_SIDE px. */
export async function compressPhoto(file: File): Promise<string> {
  if (!file.type.startsWith("image/") && file.type !== "") throw new PhotoError("type");
  const img = await loadImage(await readAsDataUrl(file));
  const w = img.naturalWidth;
  const h = img.naturalHeight;
  if (!w || !h) throw new PhotoError("decode");
  const scale = Math.min(1, MAX_SIDE / Math.max(w, h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new PhotoError("canvas");
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  const out = canvas.toDataURL("image/jpeg", QUALITY);
  if (!out.startsWith("data:image/jpeg")) throw new PhotoError("encode");
  return out;
}
