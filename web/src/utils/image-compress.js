// Reduce las imágenes pesadas (capturas y fotos de celular) antes de subirlas,
// para que el jugador no tenga que bajarles el tamaño a mano. Los cálculos puros
// no usan APIs del navegador, así se prueban con `node --test`.

// Lo máximo que se acepta al elegir el archivo; después se comprime.
export const MAX_RECEIPT_INPUT_BYTES = 25 * 1024 * 1024;
// Tamaño al que se intenta llegar al comprimir (por debajo del límite de 3 MB).
export const RECEIPT_TARGET_BYTES = 2.5 * 1024 * 1024;
const MAX_SIDE_PX = 2000;
const MIN_SIDE_PX = 800;
const QUALITIES = [0.85, 0.72, 0.6];

// Ajusta (width, height) para que el lado mayor no pase de maxSide, sin agrandar.
export function fitWithin(width, height, maxSide) {
  const longest = Math.max(width, height);
  if (longest <= maxSide) return { width, height };
  const scale = maxSide / longest;
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}

// "captura.PNG" -> "captura.jpg"; sin extensión se agrega .jpg.
export function jpegName(name) {
  const base = name.includes('.') ? name.slice(0, name.lastIndexOf('.')) : name;
  return `${base}.jpg`;
}

const toBlob = (canvas, quality) =>
  new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality));

// Devuelve el mismo archivo si ya es liviano o no es una imagen que se pueda
// recomprimir; si no, un JPEG más liviano. Si algo falla devuelve el original.
export async function compressReceiptImage(file, targetBytes = RECEIPT_TARGET_BYTES) {
  const isRaster = /^image\/(jpeg|png|webp)$/.test(file.type || '');
  if (!isRaster || file.size <= targetBytes) return file;
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    let maxSide = MAX_SIDE_PX;
    let best = null;
    while (maxSide >= MIN_SIDE_PX) {
      const { width, height } = fitWithin(bitmap.width, bitmap.height, maxSide);
      const canvas = document.createElement('canvas');
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#fff'; // los PNG con transparencia no quedan en negro
      ctx.fillRect(0, 0, width, height);
      ctx.drawImage(bitmap, 0, 0, width, height);
      for (let i = 0; i < QUALITIES.length; i += 1) {
        // eslint-disable-next-line no-await-in-loop
        const blob = await toBlob(canvas, QUALITIES[i]);
        if (blob && (!best || blob.size < best.size)) best = blob;
        if (blob && blob.size <= targetBytes) {
          bitmap.close?.();
          return new File([blob], jpegName(file.name), { type: 'image/jpeg' });
        }
      }
      maxSide = Math.round(maxSide * 0.75);
    }
    bitmap.close?.();
    return best && best.size < file.size
      ? new File([best], jpegName(file.name), { type: 'image/jpeg' })
      : file;
  } catch {
    return file;
  }
}
