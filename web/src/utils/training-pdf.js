// Cálculos de los PDF de entrenamiento. Sin dependencias, para probarlo con `node --test`.

export const DEFAULT_COLOR = '#1C4ED8';

// El color del club, o el de la app si no hay uno válido.
export const clubColor = (branding) =>
  /^#[0-9a-f]{6}$/i.test(branding?.primary_color || '') ? branding.primary_color : DEFAULT_COLOR;

// Blanco o casi negro, según cuál se lea mejor sobre ese color.
export function textOn(color) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const value = parseInt(color.slice(i, i + 2), 16) / 255;
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.4 ? '#1C252E' : '#FFFFFF';
}

export const exportFileName = (title, fallback, extension = 'pdf') =>
  `${(title || '').trim().replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 80) || fallback}.${extension}`;

const HEAD_ROWS = 3; // hora, título (hasta dos líneas) y minutos ocupan más o menos esto

// Qué cabe en la casilla de un día, para que la semana siempre sea una sola hoja.
// Devuelve las sesiones con los ejercicios que se muestran y cuántos quedan por fuera.
export function fitDay(sessions, rows) {
  const shown = sessions.slice(0, Math.max(1, Math.floor(rows / (HEAD_ROWS + 1))));
  let free = rows - shown.length * (HEAD_ROWS + 1); // cada sesión ya tiene una fila para un ejercicio o el "+N"
  const items = shown.map((session, index) => {
    const exercises = (session.exercises || []).filter((exercise) => exercise.name?.trim());
    const fair = Math.floor(free / (shown.length - index)) + 1;
    const visible = exercises.length <= fair ? exercises : exercises.slice(0, fair - 1);
    const hidden = exercises.length - visible.length;
    free -= Math.max(0, visible.length + (hidden ? 1 : 0) - 1);
    return { session, exercises: visible, hidden };
  });
  return { items, hidden: sessions.length - shown.length };
}

// Los pasos de un diagrama que tienen algo dibujado: una cancha vacía no aporta nada en papel.
export const drawnFrames = (frames) =>
  frames.filter((frame) => ['tokens', 'arrows', 'zones', 'drawings'].some((layer) => frame[layer]?.length));
