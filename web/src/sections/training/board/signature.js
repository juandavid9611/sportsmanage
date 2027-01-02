// The watermark of every downloaded picture or video: the club, who planned it and the app. It is seen through and goes
// on the grass left between the lines and the edge, so it does not get in the way of the play.

export const MARK = 'By Sports Management';
export const MARK_LOGO = '/logo.png';

const LOGO_SIDE = 96;

// A name too long for its place ends in "…".
export function fitText(text, width, measure) {
  if (measure(text) <= width) return text;
  const letters = [...text];
  while (letters.length && measure(`${letters.join('').trimEnd()}…`) > width) letters.pop();
  return letters.length ? `${letters.join('').trimEnd()}…` : '';
}

// The logo comes on white: what is not white becomes `ink`, and the rest is seen through.
export function inkOn(data, ink) {
  for (let i = 0; i < data.length; i += 4) {
    const shade = 255 - Math.min(data[i], data[i + 1], data[i + 2]);
    data[i + 3] = Math.min(255, Math.round(shade * 1.4));
    data[i] = ink;
    data[i + 1] = ink;
    data[i + 2] = ink;
  }
  return data;
}

async function loadMark(ink) {
  try {
    const image = new Image();
    image.src = MARK_LOGO;
    await image.decode();
    const canvas = Object.assign(document.createElement('canvas'), { width: LOGO_SIDE, height: LOGO_SIDE });
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(image, 0, 0, LOGO_SIDE, LOGO_SIDE);
    const pixels = ctx.getImageData(0, 0, LOGO_SIDE, LOGO_SIDE);
    inkOn(pixels.data, ink);
    ctx.putImageData(pixels, 0, 0);
    return canvas;
  } catch (error) {
    console.warn('Logo not available for the download', error);
    return null;
  }
}

// Answers what signs a canvas each time the board is drawn on it. `club` and `author`: names, either can be missing.
// `light`: the pitch is white.
export async function createSignature({ club, author, light }) {
  const ink = light ? 30 : 255;
  const logo = await loadMark(ink);

  return (canvas) => {
    const ctx = canvas.getContext('2d');
    const { width, height } = canvas;
    const side = Math.max(width, height);
    const size = side * 0.0145;
    const margin = side * 0.026;
    const line = side * 0.0125; // the middle of the free strip
    const put = (text, x, y, room, align) => {
      ctx.textAlign = align;
      ctx.fillText(fitText(text, room, (value) => ctx.measureText(value).width), x, y);
    };

    ctx.save();
    ctx.globalAlpha = 0.6;
    ctx.fillStyle = `rgb(${ink}, ${ink}, ${ink})`;
    ctx.textBaseline = 'middle';
    ctx.font = `600 ${size}px Helvetica, Arial, sans-serif`;
    if (club) put(club, margin, line, width * 0.5, 'left');
    ctx.font = `400 ${size}px Helvetica, Arial, sans-serif`;
    if (author) put(author, width - margin, line, width * 0.36, 'right');

    // A vertical pitch has its goal in the middle of the foot: there it goes to the corner.
    const logoSide = logo ? size * 1.35 : 0;
    const total = logoSide * 1.25 + ctx.measureText(MARK).width;
    const left = height > width ? width - margin - total : (width - total) / 2;
    if (logo) ctx.drawImage(logo, left, height - line - logoSide / 2, logoSide, logoSide);
    put(MARK, left + logoSide * 1.25, height - line, width, 'left');
    ctx.restore();
  };
}
