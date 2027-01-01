// The board as an image. Selection rings, handles and the marquee only make sense while editing: they are left out.
const EDITING_ONLY =
  '[data-editing], [stroke-dasharray="3 2"]';

// Draws the whole board on a canvas, as big as the canvas is, even while only a part is being looked at.
// `strip`: what is left free above and below (signature.js).
export async function drawBoard(svg, dims, canvas, strip = 0) {
  if (!svg) throw new Error('Board not mounted');
  const height = canvas.height - 2 * strip;
  const clone = svg.cloneNode(true);
  clone.setAttribute('viewBox', `0 0 ${dims.width} ${dims.height}`);
  clone.setAttribute('width', canvas.width);
  clone.setAttribute('height', height);
  // On its own it does not have the font of the page, and the default one of an image has serifs.
  clone.setAttribute('font-family', 'Helvetica, Arial, sans-serif');
  clone.querySelectorAll(EDITING_ONLY).forEach((element) => element.remove());
  const blob = new Blob([new XMLSerializer().serializeToString(clone)], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  try {
    const image = new Image();
    await new Promise((resolve, reject) => {
      image.onload = resolve;
      image.onerror = reject;
      image.src = url;
    });
    canvas.getContext('2d').drawImage(image, 0, strip, canvas.width, height);
  } finally {
    URL.revokeObjectURL(url);
  }
}

export async function boardToPng(svg, dims) {
  const canvas = document.createElement('canvas');
  canvas.width = dims.width * 2;
  canvas.height = dims.height * 2;
  await drawBoard(svg, dims, canvas);
  return canvas.toDataURL('image/png');
}
