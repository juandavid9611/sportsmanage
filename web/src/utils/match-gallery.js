// La galería de los partidos del club: fotos y videos guardados en el `media` de cada evento de tipo partido
// (`/events/{id}/media`). Sin dependencias, para probarlo con `node --test`.
// Los tipos y topes son los mismos que valida la API (api/core/event_media.py).

export const MAX_FILES_PER_UPLOAD = 20;
export const MAX_IMAGE_BYTES = 25 * 1024 * 1024;
export const MAX_VIDEO_BYTES = 500 * 1024 * 1024;

// Tipo canónico por extensión: el mismo valor va en la URL prefirmada y en el PUT a S3 (la firma incluye el
// Content-Type). Se deduce de la extensión y no de `file.type`, que en iPhone puede venir vacío y en Mac trae
// variantes como video/x-m4v que la API no acepta.
const TYPE_BY_EXTENSION = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  gif: 'image/gif',
  mp4: 'video/mp4',
  m4v: 'video/mp4',
  mov: 'video/quicktime',
  webm: 'video/webm',
};

// `accept` de react-dropzone para la galería.
export const GALLERY_ACCEPT = {
  'image/jpeg': ['.jpg', '.jpeg'],
  'image/png': ['.png'],
  'image/webp': ['.webp'],
  'image/gif': ['.gif'],
  'video/mp4': ['.mp4', '.m4v'],
  'video/quicktime': ['.mov'],
  'video/webm': ['.webm'],
};

const extensionOf = (name) => (name || '').split('.').pop().toLowerCase();

// El Content-Type de un archivo de la galería, o null si no es una foto o un video aceptado.
export function galleryContentType(file) {
  return TYPE_BY_EXTENSION[extensionOf(file?.name)] ?? null;
}

export const isVideoName = (name) =>
  (TYPE_BY_EXTENSION[extensionOf(name)] || '').startsWith('video/');

// Por qué no se puede subir un archivo: 'type' (no es foto ni video aceptado), 'size' (vacío o pasa el tope de
// su tipo), o null si se puede.
export function galleryFileProblem(file) {
  const contentType = galleryContentType(file);
  if (!contentType) return 'type';
  const cap = contentType.startsWith('video/') ? MAX_VIDEO_BYTES : MAX_IMAGE_BYTES;
  if (!(file.size > 0 && file.size <= cap)) return 'size';
  return null;
}

const startMs = (event) => {
  const ms = Date.parse(event?.start_at ?? '');
  return Number.isNaN(ms) ? 0 : ms;
};

// Los partidos (eventos de la API, snake_case) del más reciente al más antiguo.
export function newestMatchesFirst(events) {
  return (events || [])
    .filter((event) => event?.category === 'match')
    .sort((a, b) => startMs(b) - startMs(a) || String(a.id).localeCompare(String(b.id)));
}

// Los partidos que ya tienen fotos o videos, del más reciente al más antiguo.
export function matchesWithMedia(events) {
  return newestMatchesFirst(events).filter((event) => event.media?.length);
}

// El nombre de un partido en la galería: "vs Rival" si tiene rival, si no su título.
export function matchLabel(event) {
  const opponent = (event?.opponent || '').trim();
  return opponent ? `vs ${opponent}` : event?.title || '';
}

// El marcador "2 - 1" de un partido, o '' si no tiene.
export function matchScore(event) {
  const { scores } = event || {};
  if (!scores || scores.home == null || scores.away == null) return '';
  return `${scores.home} - ${scores.away}`;
}

// Las diapositivas del Lightbox (yet-another-react-lightbox) para la galería de un partido. Los .mov se anuncian
// como video/mp4: Chrome reproduce un .mov en H.264 así y no con video/quicktime.
export function toSlides(media) {
  return (media || []).map((item) =>
    item.kind === 'video'
      ? {
          type: 'video',
          sources: [
            { src: item.url, type: extensionOf(item.key) === 'webm' ? 'video/webm' : 'video/mp4' },
          ],
        }
      : { src: item.url }
  );
}
