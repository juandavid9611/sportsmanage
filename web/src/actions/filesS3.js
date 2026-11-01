// Ruta relativa con extensión: `node --test` (ESM) no resuelve el alias `src/`.
// eslint-disable-next-line import/extensions
import { UploadError } from '../utils/upload-errors.js';

export async function uploadFileToS3(file, presignedUrl) {
  let res;
  try {
    res = await fetch(presignedUrl, {
      method: 'PUT',
      body: file,
      headers: {
        'Content-Type': file.type,
      },
    });
  } catch (error) {
    // fetch rechaza por red caída o por CORS (Safari: TypeError "Load failed").
    throw new UploadError('network');
  }
  // fetch solo rechaza por errores de red — un 403/500 de S3 llega como una
  // respuesta normal, así que hay que revisarla o "se subió" aunque no.
  if (!res.ok) {
    throw new UploadError('http', res.status);
  }
  return res;
}
