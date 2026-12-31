// Errores de la subida a S3 con URL prefirmada, sin dependencias para poder
// probarlos con `node --test`. Safari reporta cualquier fallo de red o de CORS
// de fetch como el TypeError "Load failed", que no le dice nada a la persona.

const UPLOAD_ERROR_MESSAGES = {
  http: (status) => `S3 upload failed (${status})`,
  network: () => 'S3 upload network error',
  read: () => 'Could not read the file before uploading',
  type: () => 'Unsupported file type',
  heic: () => 'HEIC/HEIF files are not supported',
};

export class UploadError extends Error {
  constructor(code, status) {
    super(UPLOAD_ERROR_MESSAGES[code](status));
    this.name = 'UploadError';
    // 'network' (fetch rechazó) | 'http' (S3 respondió con error) | 'read' (no se pudo
    // leer el archivo) | 'type' (extensión desconocida) | 'heic' (HEIC/HEIF no aceptado)
    this.code = code;
    this.status = status;
    this.fileNames = []; // archivos que fallaron (los llena uploadAll)
  }
}

// Clave de traducción para explicar qué pasó, o null si el error no es de la
// subida (por ejemplo un 409 del backend, que ya trae su propio mensaje).
export function uploadErrorKey(error, { online = true } = {}) {
  if (!(error instanceof UploadError)) return null;
  if (error.code === 'heic') return 'label_upload_error_heic';
  if (error.code === 'type') return 'label_upload_error_type';
  if (error.code === 'read') return 'label_upload_error_unreadable';
  if (!online) return 'label_upload_error_offline';
  if (error.code === 'network') return 'label_upload_error_network';
  if (error.status === 413) return 'label_upload_error_too_large';
  if (error.status === 400 || error.status === 403) return 'label_upload_error_expired';
  return 'label_upload_error_server';
}

// Los textos base hablan del comprobante de pago. Para fotos (productos), estos los reemplazan.
export const PHOTO_ERROR_KEYS = {
  label_upload_error_heic: 'label_photo_upload_error_heic',
  label_upload_error_offline: 'label_photo_upload_error_offline',
  label_upload_error_network: 'label_photo_upload_error_network',
  label_upload_error_expired: 'label_photo_upload_error_expired',
};

// Mensaje listo para mostrar: el motivo (traducido) y, si se sabe, CUÁLES archivos
// fallaron. `t` se inyecta para poder probarlo sin i18n. null si el error no es de
// la subida (p. ej. un 409 del backend, que ya trae su propio mensaje).
export function describeUploadFailure(error, { online = true, t, keys = {} }) {
  const key = uploadErrorKey(error, { online });
  if (!key) return null;
  const reason = t(keys[key] || key);
  if (!error.fileNames?.length) return reason;
  return `${t('label_upload_failed_files', { names: error.fileNames.join(', ') })} ${reason}`;
}

// Sube todos los archivos y espera a que TODOS terminen (allSettled), para no
// dejar subidas a medias sin avisar. Si alguno falla lanza el primer error con
// `fileNames` = los archivos que fallaron. `labelOf` permite mostrar el nombre
// original (sin el prefijo de fecha).
export async function uploadAll(files, uploadOne, labelOf = (file) => file.name) {
  const results = await Promise.allSettled(files.map((file) => uploadOne(file)));
  const failed = results
    .map((result, index) => ({ result, file: files[index] }))
    .filter(({ result }) => result.status === 'rejected');
  if (!failed.length) return results.map((result) => result.value);
  const error = failed[0].result.reason;
  const fileNames = failed.map(({ file }) => labelOf(file));
  if (error instanceof UploadError) {
    error.fileNames = fileNames;
    throw error;
  }
  const wrapped = new UploadError('network');
  wrapped.message = error?.message || wrapped.message;
  wrapped.fileNames = fileNames;
  throw wrapped;
}

// Decide si el envío puede empezar: 'busy' (ya hay uno en curso: evita duplicar
// el abono), 'invalid' (error de cuotas que se muestra al usuario) o 'go'.
export function uploadGate({ uploading, installmentError }) {
  if (uploading) return 'busy';
  if (installmentError) return 'invalid';
  return 'go';
}

// Formatos de un `accept` de react-dropzone para mostrarlos (p. ej. "JPG, PNG, WEBP"),
// o null si acepta cualquier imagen (`image/*`) o no se puede listar.
export function acceptedFormats(accept) {
  const types = Object.keys(accept || {});
  if (!types.length || types.some((type) => type.endsWith('/*'))) return null;
  const labels = types.map((type) => {
    const subtype = type.split('/')[1].toUpperCase();
    return subtype === 'JPEG' ? 'JPG' : subtype;
  });
  return labels.join(', ');
}

// Códigos de rechazo de react-dropzone → { key, values } de traducción. El texto
// de formato no soportado sale de `accept`, para que diga lo que de verdad se acepta.
export function rejectionError(code, accept) {
  if (code === 'file-too-large') return { key: 'label_upload_rejected_too_large' };
  if (code === 'too-many-files') return { key: 'label_upload_rejected_count' };
  if (code === 'file-invalid-type') {
    const formats = acceptedFormats(accept);
    return formats
      ? { key: 'label_upload_rejected_type', values: { formats } }
      : { key: 'label_upload_rejected_type_any' };
  }
  return null;
}
