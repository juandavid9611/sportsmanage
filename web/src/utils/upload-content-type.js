// Tipo MIME de un archivo a subir, sin dependencias para poder probarlo con
// `node --test`. En iPhone `file.type` puede venir vacío (p. ej. HEIC o archivos
// de iCloud); entonces se deduce de la extensión. El mismo valor debe usarse al
// pedir la URL prefirmada y en el PUT a S3, porque la firma incluye el Content-Type.

const CONTENT_TYPE_BY_EXTENSION = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  gif: 'image/gif',
  heic: 'image/heic',
  heif: 'image/heif',
  pdf: 'application/pdf',
};

export function contentTypeFor(file) {
  if (file?.type) return file.type;
  const extension = (file?.name || '').split('.').pop().toLowerCase();
  return CONTENT_TYPE_BY_EXTENSION[extension] || 'application/octet-stream';
}

// `accept` de react-dropzone para campos de imagen. `image/*` solo compara file.type,
// que en iPhone puede venir vacío para HEIC; las extensiones cubren ese caso.
export const IMAGE_ACCEPT = { 'image/*': ['.heic', '.heif'] };
