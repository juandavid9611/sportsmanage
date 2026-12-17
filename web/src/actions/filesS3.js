// Ruta relativa con extensión: `node --test` (ESM) no resuelve el alias `src/`.
// eslint-disable-next-line import/extensions
import { UploadError } from '../utils/upload-errors.js';
// eslint-disable-next-line import/extensions
import { contentTypeFor } from '../utils/upload-content-type.js';

// Esperas entre intentos (ms): 3 intentos en total, con 1 s y luego 3 s de pausa.
const RETRY_DELAYS_MS = [1000, 3000];
const defaultSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Por encima de este tamaño no se copia el archivo a memoria: se pasa el File
// directo a fetch, que lo lee en streaming desde el disco. readFileBytes carga
// todo en un ArrayBuffer, y varios módulos (gestor de archivos, productos...)
// no tienen el tope de 3 MB del formulario de pagos.
export const MAX_BUFFERED_FILE_BYTES = 5 * 1024 * 1024;

// Lee los bytes del archivo ANTES de enviarlos. En iPhone el selector puede
// entregar un archivo de iCloud o temporal que ya no se puede leer; si eso pasa
// durante el PUT, fetch lo reporta igual que una red caída ("Load failed").
// Una sola copia en memoria (solo para archivos de hasta MAX_BUFFERED_FILE_BYTES)
// que se reutiliza en cada reintento; el ArrayBuffer se envía tal cual, sin armar
// otro Blob.
async function readFileBytes(file) {
  try {
    if (typeof file.arrayBuffer === 'function') return await file.arrayBuffer();
    return await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsArrayBuffer(file);
    });
  } catch (error) {
    throw new UploadError('read');
  }
}

// Reintenta solo si fetch rechaza (red). Repetir el PUT a la misma URL
// prefirmada es seguro: reemplaza el mismo objeto, no crea otro. Una respuesta
// HTTP de S3 (403, 500...) NO se reintenta. `sleep` es inyectable para las pruebas.
// `contentType`: el que se firmó en la URL, si quien llama lo eligió (la galería usa uno canónico por extensión).
export async function uploadFileToS3(
  file,
  presignedUrl,
  { sleep = defaultSleep, contentType: signed } = {}
) {
  // Antes de leer o enviar nada: una extensión desconocida se rechaza con un
  // UploadError('type') claro (y no cae en el reintento de red de abajo).
  const contentType = signed || contentTypeFor(file);
  // Archivos grandes: el File va directo (sin la comprobación previa de lectura:
  // si el navegador no puede leerlo, fetch lo reportará como error de red).
  const body = file.size > MAX_BUFFERED_FILE_BYTES ? file : await readFileBytes(file);

  let res;
  for (let attempt = 0; ; attempt += 1) {
    try {
      // Content-Type debe coincidir con el de la URL prefirmada.
      // eslint-disable-next-line no-await-in-loop
      res = await fetch(presignedUrl, {
        method: 'PUT',
        body,
        headers: { 'Content-Type': contentType },
      });
      break;
    } catch (error) {
      // fetch rechaza por red caída o por CORS (Safari: TypeError "Load failed").
      if (attempt >= RETRY_DELAYS_MS.length) throw new UploadError('network');
      // eslint-disable-next-line no-await-in-loop
      await sleep(RETRY_DELAYS_MS[attempt]);
    }
  }
  // fetch solo rechaza por errores de red — un 403/500 de S3 llega como una
  // respuesta normal, así que hay que revisarla o "se subió" aunque no.
  if (!res.ok) {
    throw new UploadError('http', res.status);
  }
  return res;
}
