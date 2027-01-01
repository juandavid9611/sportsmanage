// What every downloaded picture or video says around the board: the club, who planned it and the mark of the app.
// It goes on two white strips outside the board, so it never covers a piece.

export const MARK = 'By Sports Management';
export const MARK_LOGO = '/logo.png';

const STRIP = 0.045; // of the longest side
const even = (value) => Math.round(value / 2) * 2; // what H.264 asks for

// A board of `width` x `height` with its two strips.
export function signedSize(width, height) {
  const strip = even(Math.max(width, height) * STRIP);
  return { width: even(width), height: even(height) + 2 * strip, strip };
}

// A name too long for its place ends in "…".
export function fitText(text, width, measure) {
  if (measure(text) <= width) return text;
  const letters = [...text];
  while (letters.length && measure(`${letters.join('').trimEnd()}…`) > width) letters.pop();
  return letters.length ? `${letters.join('').trimEnd()}…` : '';
}

async function loadMark() {
  try {
    const image = new Image();
    image.src = MARK_LOGO;
    await image.decode();
    return image;
  } catch (error) {
    console.warn('Logo not available for the download', error);
    return null;
  }
}

// `club` and `author`: names, either can be missing.
export async function signCanvas(canvas, strip, { club, author }) {
  const logo = await loadMark();
  const ctx = canvas.getContext('2d');
  const { width, height } = canvas;
  const margin = strip * 0.4;
  const put = (text, x, y, room, { size, weight, color, align }) => {
    ctx.font = `${weight} ${Math.round(strip * size)}px Helvetica, Arial, sans-serif`;
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.fillText(fitText(text, room, (value) => ctx.measureText(value).width), x, y);
  };

  ctx.fillStyle = '#FFFFFF';
  ctx.fillRect(0, 0, width, height);
  ctx.textBaseline = 'middle';
  if (club) put(club, margin, strip / 2, width * 0.55, { size: 0.48, weight: 700, color: '#1C252E', align: 'left' });
  if (author) {
    put(author, width - margin, strip / 2, width * 0.38, { size: 0.38, weight: 400, color: '#637381', align: 'right' });
  }

  const side = strip * 0.7;
  const middle = height - strip / 2;
  put(MARK, width / 2 + side / 2, middle, width * 0.8, { size: 0.36, weight: 400, color: '#919EAB', align: 'center' });
  if (logo) {
    const left = width / 2 - ctx.measureText(MARK).width / 2 - side * 0.65;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(logo, left, middle - side / 2, side, side);
  }
}
