import { TokenShape } from './shapes';
import { toViewBox, handlesOf, tokenRotateAnchor } from './geometry';

// ----------------------------------------------------------------------
// What is only seen while editing: handles, drafts of what is being drawn and the selection box.

const DASHED = { fill: 'none', stroke: '#fff', strokeDasharray: '4 3', strokeWidth: 2 };
const HANDLE = { fill: '#fff', stroke: '#212121', strokeWidth: 1.5 };

const CURSOR = { resize: 'nwse-resize', rotate: 'grab', start: 'move', end: 'move', middle: 'grab' };

// The board knows which one was pressed by its data-handle (see tactical-board).
export function Handles({ item, dims }) {
  const handles = handlesOf(item, dims);
  const rotate = handles.find(({ handle }) => handle === 'rotate');
  const anchor =
    rotate &&
    tokenRotateAnchor(toViewBox(item, dims), item.type, item.scale || 1, item.facing ?? item.rotation ?? 0);
  return (
    <g data-editing>
      {anchor && (
        <line
          x1={anchor.x}
          y1={anchor.y}
          x2={rotate.x}
          y2={rotate.y}
          stroke="#212121"
          strokeWidth={1}
          strokeDasharray="2 2"
        />
      )}
      {handles.map(({ handle, x, y }) =>
        handle === 'resize' ? (
          <rect
            key={handle}
            data-handle={handle}
            x={x - 5}
            y={y - 5}
            width={10}
            height={10}
            {...HANDLE}
            style={{ cursor: CURSOR[handle] }}
          />
        ) : (
          <circle
            key={handle}
            data-handle={handle}
            cx={x}
            cy={y}
            r={handle === 'middle' ? 6 : 5}
            {...HANDLE}
            fill={handle === 'middle' ? '#ffca28' : '#fff'}
            style={{ cursor: CURSOR[handle] }}
          />
        )
      )}
    </g>
  );
}

export function ZoneDraft({ subtype, start, end, dims }) {
  if (subtype === 'rect') {
    const p = toViewBox({ x: Math.min(start.x, end.x), y: Math.min(start.y, end.y) }, dims);
    return (
      <rect
        x={p.x}
        y={p.y}
        width={(Math.abs(end.x - start.x) / 100) * dims.width}
        height={(Math.abs(end.y - start.y) / 100) * dims.height}
        {...DASHED}
      />
    );
  }
  const c = toViewBox(start, dims);
  return <circle cx={c.x} cy={c.y} r={(Math.hypot(end.x - start.x, end.y - start.y) / 100) * dims.width} {...DASHED} />;
}

// Only a guide: without pointer events, its dots do not swallow the click meant for the pitch beneath them.
export function PolygonDraft({ points: vertices, preview, dims }) {
  const points = vertices.map((point) => toViewBox(point, dims));
  const last = points[points.length - 1];
  const end = preview ? toViewBox(preview, dims) : null;
  const canClose = points.length >= 3;
  return (
    <g style={{ pointerEvents: 'none' }}>
      <path d={points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x} ${p.y}`).join(' ')} {...DASHED} />
      {end && <line x1={last.x} y1={last.y} x2={end.x} y2={end.y} {...DASHED} />}
      {points.map((p, i) => (
        <circle
          key={i}
          cx={p.x}
          cy={p.y}
          r={i === 0 && canClose ? 7 : 3.5}
          fill={i === 0 && canClose ? '#ab47bc' : '#fff'}
          stroke="#ab47bc"
          strokeWidth={1.5}
        />
      ))}
    </g>
  );
}

export function ArrowDraft({ start, end, dims }) {
  const p1 = toViewBox(start, dims);
  const p2 = toViewBox(end, dims);
  return <path d={`M ${p1.x} ${p1.y} L ${p2.x} ${p2.y}`} {...DASHED} />;
}

export function Marquee({ start, end, dims }) {
  const p0 = toViewBox({ x: Math.min(start.x, end.x), y: Math.min(start.y, end.y) }, dims);
  const p1 = toViewBox({ x: Math.max(start.x, end.x), y: Math.max(start.y, end.y) }, dims);
  return (
    <rect
      data-editing
      x={p0.x}
      y={p0.y}
      width={p1.x - p0.x}
      height={p1.y - p0.y}
      fill="rgba(21,101,192,0.15)"
      stroke="#1565c0"
      strokeWidth={1}
      strokeDasharray="4 3"
    />
  );
}

export function DeleteBadge({ point: { x, y }, label }) {
  const line = { stroke: '#fff', strokeWidth: 1.6, strokeLinecap: 'round' };
  return (
    <g data-editing data-handle="delete" role="button" aria-label={label} style={{ cursor: 'pointer' }}>
      <title>{label}</title>
      <circle cx={x} cy={y} r={9} fill="#d32f2f" stroke="#fff" strokeWidth={1.5} />
      <line x1={x - 3.5} y1={y - 3.5} x2={x + 3.5} y2={y + 3.5} {...line} />
      <line x1={x + 3.5} y1={y - 3.5} x2={x - 3.5} y2={y + 3.5} {...line} />
    </g>
  );
}

// Where each piece was in the step before, and the way it took.
export function Trails({ trails, dims }) {
  return trails.map(({ token, target, control }) => {
    const [from, to] = [toViewBox(token, dims), toViewBox(target, dims)];
    const middle = control && toViewBox(control, dims);
    return (
      <g key={token.id} data-editing opacity={0.4} pointerEvents="none">
        <path
          d={`M ${from.x} ${from.y} ${middle ? `Q ${middle.x} ${middle.y}` : 'L'} ${to.x} ${to.y}`}
          fill="none"
          stroke={dims.dark ? '#ffffff' : '#212121'}
          strokeWidth={2}
          strokeDasharray="2 4"
        />
        <g
          transform={`translate(${from.x} ${from.y}) rotate(${token.rotation || 0}) scale(${token.scale || 1}) translate(${-from.x} ${-from.y})`}
        >
          <TokenShape token={token} dims={dims} />
        </g>
      </g>
    );
  });
}
