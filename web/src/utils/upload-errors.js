// Errores de la subida a S3 con URL prefirmada, sin dependencias para poder
// probarlos con `node --test`. Safari reporta cualquier fallo de red o de CORS
// de fetch como el TypeError "Load failed", que no le dice nada a la persona.

const UPLOAD_ERROR_MESSAGES = {
  http: (status) => `S3 upload failed (${status})`,
  network: () => 'S3 upload network error',
  read: () => 'Could not read the file before uploading',
};

export class UploadError extends Error {
  constructor(code, status) {
    super(UPLOAD_ERROR_MESSAGES[code](status));
    this.name = 'UploadError';
    this.code = code; // 'network' (fetch rechazó) | 'http' (S3 respondió con error) | 'read' (no se pudo leer el archivo)
    this.status = status;
  }
}

// Clave de traducción para explicar qué pasó, o null si el error no es de la
// subida (por ejemplo un 409 del backend, que ya trae su propio mensaje).
export function uploadErrorKey(error, { online = true } = {}) {
  if (!(error instanceof UploadError)) return null;
  if (error.code === 'read') return 'label_upload_error_unreadable';
  if (!online) return 'label_upload_error_offline';
  if (error.code === 'network') return 'label_upload_error_network';
  if (error.status === 413) return 'label_upload_error_too_large';
  if (error.status === 400 || error.status === 403) return 'label_upload_error_expired';
  return 'label_upload_error_server';
}

// Códigos de rechazo de react-dropzone → clave de traducción.
const REJECTION_KEYS = {
  'file-too-large': 'label_upload_rejected_too_large',
  'file-invalid-type': 'label_upload_rejected_type',
  'too-many-files': 'label_upload_rejected_count',
};

export function rejectionErrorKey(code) {
  return REJECTION_KEYS[code] || null;
}
