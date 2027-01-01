// An MP4 made in the browser, frame by frame: it does not depend on how fast the computer is, and nothing is uploaded.

const FPS = 30;
const LONG_SIDE = 1280;

// This browser cannot make an MP4 that opens everywhere (H.264).
export class VideoNotSupported extends Error {}

const even = (value) => Math.round(value / 2) * 2; // what H.264 asks for

// `drawAt(seconds, canvas)` leaves on the canvas the picture of that moment. Answers the file as a Blob.
export async function recordVideo({ dims, seconds, drawAt, onProgress, signal }) {
  const { Output, Quality, CanvasSource, BufferTarget, canEncodeVideo, Mp4OutputFormat } = await import('mediabunny');
  const scale = LONG_SIDE / Math.max(dims.width, dims.height);
  const size = { width: even(dims.width * scale), height: even(dims.height * scale) };
  const quality = new Quality('high');
  if (!(await canEncodeVideo('avc', { ...size, quality, frameRate: FPS }))) throw new VideoNotSupported();

  const canvas = Object.assign(document.createElement('canvas'), size);
  const source = new CanvasSource(canvas, { codec: 'avc', quality });
  const output = new Output({ format: new Mp4OutputFormat(), target: new BufferTarget() });
  output.addVideoTrack(source, { frameRate: FPS });
  await output.start();
  try {
    const total = Math.ceil(seconds * FPS);
    for (let frame = 0; frame < total; frame += 1) {
      signal.throwIfAborted();
      // One after another: each picture is drawn on the same canvas.
      // eslint-disable-next-line no-await-in-loop
      await drawAt(frame / FPS, canvas);
      // eslint-disable-next-line no-await-in-loop
      await source.add(frame / FPS, 1 / FPS);
      onProgress((frame + 1) / total);
    }
    await output.finalize();
  } catch (error) {
    await output.cancel();
    throw error;
  }
  return new Blob([output.target.buffer], { type: 'video/mp4' });
}
