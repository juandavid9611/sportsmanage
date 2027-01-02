// The board as a PNG data url. Selection rings, handles and the marquee only make sense while editing: they are left out.
const EDITING_ONLY =
  '[data-editing], [stroke-dasharray="3 2"]';

export async function boardToPng(svg, dims) {
  if (!svg) throw new Error('Board not mounted');
  const clone = svg.cloneNode(true);
  // The whole board, even while only a part is being looked at.
  clone.setAttribute('viewBox', `0 0 ${dims.width} ${dims.height}`);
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
    const canvas = document.createElement('canvas');
    canvas.width = dims.width * 2;
    canvas.height = dims.height * 2;
    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/png');
  } finally {
    URL.revokeObjectURL(url);
  }
}
