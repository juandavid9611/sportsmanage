import { memo } from 'react';

import { ARROW_MAP, TOKEN_MAP, BALL_RADIUS, TOKEN_RADIUS } from './config';
import {
  endAngle,
  curvePath,
  toViewBox,
  arrowCurve,
  zigzagPath,
  curveMiddle,
  pathFromPoints,
  pentagonPoints,
  coverShadowPath,
} from './geometry';

// ----------------------------------------------------------------------
// Memoized: while one piece is dragged, the rest of the board keeps its drawing.

// 0 (black) to 1 (white), enough to choose an outline that contrasts.
const luminance = (hex) =>
  [0.299, 0.587, 0.114].reduce((sum, weight, i) => sum + (weight * parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16)) / 255, 0);

export const TokenShape = memo(({ token, dims, selected }) => {
  const config = TOKEN_MAP[token.type];
  const { x: cx, y: cy } = toViewBox(token, dims);

  if (token.type === 'text') {
    const text = token.label || '…';
    return (
      <g>
        <text
          x={cx}
          y={cy}
          textAnchor="middle"
          dominantBaseline="central"
          fill={token.color || config.color}
          stroke={token.color && luminance(token.color) < 0.4 ? '#ffffff' : '#212121'}
          strokeWidth={3}
          strokeLinejoin="round"
          paintOrder="stroke"
          fontSize={15}
          fontWeight={700}
        >
          {text}
        </text>
        {selected && (
          <rect
            x={cx - text.length * 4.5 - 6}
            y={cy - 13}
            width={text.length * 9 + 12}
            height={26}
            fill="none"
            stroke="#212121"
            strokeDasharray="3 2"
          />
        )}
      </g>
    );
  }

  if (token.type === 'cone') {
    const s = 11;
    return (
      <g>
        <polygon
          points={`${cx},${cy - s} ${cx - s},${cy + s} ${cx + s},${cy + s}`}
          fill={config.color}
          stroke="#fff"
          strokeWidth={1.5}
        />
        {selected && (
          <circle cx={cx} cy={cy} r={s + 5} fill="none" stroke="#fff" strokeDasharray="3 2" />
        )}
      </g>
    );
  }

  if (token.type === 'ball') {
    const r = BALL_RADIUS;
    const pentR = r * 0.42;
    const pentagon = pentagonPoints(cx, cy, pentR);
    const seams = pentagon.map((p, i) => {
      const angle = ((-90 + i * 72) * Math.PI) / 180;
      const ex = cx + r * 0.94 * Math.cos(angle);
      const ey = cy + r * 0.94 * Math.sin(angle);
      return (
        <line
          key={i}
          x1={p[0]}
          y1={p[1]}
          x2={ex}
          y2={ey}
          stroke="#212121"
          strokeWidth={r * 0.13}
          strokeLinecap="round"
        />
      );
    });
    return (
      <g>
        <circle cx={cx} cy={cy} r={r} fill="#fdfdfd" stroke="#212121" strokeWidth={r * 0.14} />
        {seams}
        <polygon points={pentagon.map((p) => p.join(',')).join(' ')} fill="#212121" />
        {selected && (
          <circle
            cx={cx}
            cy={cy}
            r={BALL_RADIUS + 5}
            fill="none"
            stroke="#212121"
            strokeDasharray="3 2"
          />
        )}
      </g>
    );
  }

  if (token.type === 'mini_goal') {
    const w = 26;
    const h = 14;
    return (
      <g>
        <path
          d={`M ${cx - w / 2} ${cy + h / 2} L ${cx - w / 2} ${cy - h / 2} L ${cx + w / 2} ${cy - h / 2} L ${cx + w / 2} ${cy + h / 2}`}
          fill="none"
          stroke={config.color}
          strokeWidth={3}
        />
        {selected && (
          <rect
            x={cx - w / 2 - 5}
            y={cy - h / 2 - 5}
            width={w + 10}
            height={h + 10}
            fill="none"
            stroke="#212121"
            strokeDasharray="3 2"
          />
        )}
      </g>
    );
  }

  if (token.type === 'hurdle') {
    const w = 24;
    const barH = 5;
    const legH = 10;
    return (
      <g>
        <rect x={cx - w / 2} y={cy - legH / 2} width={4} height={legH} fill="#455a64" />
        <rect x={cx + w / 2 - 4} y={cy - legH / 2} width={4} height={legH} fill="#455a64" />
        <rect
          x={cx - w / 2}
          y={cy - legH / 2 - barH}
          width={w}
          height={barH}
          fill={config.color}
          stroke="#fff"
          strokeWidth={1}
        />
        {selected && (
          <rect
            x={cx - w / 2 - 5}
            y={cy - legH / 2 - barH - 5}
            width={w + 10}
            height={legH + barH + 10}
            fill="none"
            stroke="#212121"
            strokeDasharray="3 2"
          />
        )}
      </g>
    );
  }

  if (token.type === 'pole') {
    const h = 22;
    return (
      <g>
        <line
          x1={cx}
          y1={cy + h / 2}
          x2={cx}
          y2={cy - h / 2}
          stroke={config.color}
          strokeWidth={3}
          strokeLinecap="round"
        />
        <circle cx={cx} cy={cy - h / 2} r={3} fill={config.color} />
        {selected && (
          <circle cx={cx} cy={cy} r={h / 2 + 5} fill="none" stroke="#212121" strokeDasharray="3 2" />
        )}
      </g>
    );
  }

  if (token.type === 'ladder') {
    const w = 34;
    const h = 12;
    const rungs = 4;
    const rungEls = [];
    for (let i = 1; i < rungs; i += 1) {
      const rx = cx - w / 2 + (w / rungs) * i;
      rungEls.push(
        <line key={i} x1={rx} y1={cy - h / 2} x2={rx} y2={cy + h / 2} stroke={config.color} strokeWidth={1.5} />
      );
    }
    return (
      <g>
        <rect x={cx - w / 2} y={cy - h / 2} width={w} height={h} fill="none" stroke={config.color} strokeWidth={2} />
        {rungEls}
        {selected && (
          <rect
            x={cx - w / 2 - 5}
            y={cy - h / 2 - 5}
            width={w + 10}
            height={h + 10}
            fill="none"
            stroke="#212121"
            strokeDasharray="3 2"
          />
        )}
      </g>
    );
  }

  if (token.type === 'marker') {
    const r = 8;
    return (
      <g>
        <circle cx={cx} cy={cy} r={r} fill={token.color || config.color} stroke="#fff" strokeWidth={1.5} />
        {selected && (
          <circle cx={cx} cy={cy} r={r + 5} fill="none" stroke="#212121" strokeDasharray="3 2" />
        )}
      </g>
    );
  }

  if (token.type === 'agility_ring') {
    const r = 11;
    return (
      <g>
        <circle cx={cx} cy={cy} r={r} fill="none" stroke={config.color} strokeWidth={4} />
        {selected && (
          <circle cx={cx} cy={cy} r={r + 6} fill="none" stroke="#212121" strokeDasharray="3 2" />
        )}
      </g>
    );
  }

  if (token.type === 'mat') {
    const w = 26;
    const h = 15;
    return (
      <g>
        <rect x={cx - w / 2} y={cy - h / 2} width={w} height={h} rx={2} fill={config.color} stroke="#fff" strokeWidth={1.5} />
        {selected && (
          <rect
            x={cx - w / 2 - 5}
            y={cy - h / 2 - 5}
            width={w + 10}
            height={h + 10}
            fill="none"
            stroke="#212121"
            strokeDasharray="3 2"
          />
        )}
      </g>
    );
  }

  if (token.type === 'dummy') {
    return (
      <g>
        <circle cx={cx} cy={cy - 9} r={5} fill={config.color} stroke="#fff" strokeWidth={1} />
        <rect x={cx - 6} y={cy - 4} width={12} height={16} rx={4} fill={config.color} stroke="#fff" strokeWidth={1} />
        {selected && (
          <circle cx={cx} cy={cy} r={16} fill="none" stroke="#212121" strokeDasharray="3 2" />
        )}
      </g>
    );
  }

  if (token.type === 'goal_f7' || token.type === 'goal_f11') {
    const w = token.type === 'goal_f7' ? 40 : 52;
    const h = 14;
    const net = Array.from({ length: Math.round(w / 6) - 1 }, (_, i) => cx - w / 2 + ((i + 1) * w) / Math.round(w / 6));
    return (
      <g>
        <rect x={cx - w / 2} y={cy - h / 2} width={w} height={h} fill="rgba(255,255,255,0.18)" />
        {net.map((x) => (
          <line key={x} x1={x} y1={cy - h / 2} x2={x} y2={cy + h / 2} stroke="#90a4ae" strokeWidth={0.8} />
        ))}
        <path
          d={`M ${cx - w / 2} ${cy + h / 2} V ${cy - h / 2} H ${cx + w / 2} V ${cy + h / 2}`}
          fill="none"
          stroke="#455a64"
          strokeWidth={5}
        />
        <path
          d={`M ${cx - w / 2} ${cy + h / 2} V ${cy - h / 2} H ${cx + w / 2} V ${cy + h / 2}`}
          fill="none"
          stroke={config.color}
          strokeWidth={3}
        />
        {selected && (
          <rect
            x={cx - w / 2 - 6}
            y={cy - h / 2 - 6}
            width={w + 12}
            height={h + 12}
            fill="none"
            stroke="#212121"
            strokeDasharray="3 2"
          />
        )}
      </g>
    );
  }

  if (token.type === 'plate') {
    return (
      <g>
        <circle cx={cx} cy={cy} r={8} fill={token.color || config.color} stroke="#fff" strokeWidth={1.5} />
        <circle cx={cx} cy={cy} r={3} fill="rgba(0,0,0,0.35)" />
        {selected && <circle cx={cx} cy={cy} r={13} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (token.type === 'rebounder') {
    return (
      <g>
        <line x1={cx - 11} y1={cy + 7} x2={cx - 7} y2={cy} stroke="#455a64" strokeWidth={3} strokeLinecap="round" />
        <line x1={cx + 11} y1={cy + 7} x2={cx + 7} y2={cy} stroke="#455a64" strokeWidth={3} strokeLinecap="round" />
        <rect x={cx - 15} y={cy - 6} width={30} height={7} rx={2} fill={config.color} stroke="#fff" strokeWidth={1.5} />
        {selected && <circle cx={cx} cy={cy} r={20} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (token.type === 'bibs') {
    return (
      <g>
        <path
          d={`M ${cx - 9} ${cy - 10} H ${cx - 4} A 4 4 0 0 0 ${cx + 4} ${cy - 10} H ${cx + 9} V ${cy + 11} H ${cx - 9} Z`}
          fill={token.color || config.color}
          stroke="#fff"
          strokeWidth={1.5}
          strokeLinejoin="round"
        />
        {selected && <circle cx={cx} cy={cy} r={17} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  return (
    <g>
      {token.shadow && (
        <path
          d={coverShadowPath({ x: cx, y: cy })}
          transform={`rotate(${token.facing || 0} ${cx} ${cy})`}
          fill={dims.dark ? '#ffffff' : '#000000'}
          fillOpacity={0.25}
          pointerEvents="none"
        />
      )}
      {typeof token.facing === 'number' && (
        <path
          d={`M ${cx - 7} ${cy - TOKEN_RADIUS - 1} L ${cx} ${cy - TOKEN_RADIUS - 10} L ${cx + 7} ${cy - TOKEN_RADIUS - 1} Z`}
          transform={`rotate(${token.facing} ${cx} ${cy})`}
          fill={token.color || config.color}
          stroke="#fff"
          strokeWidth={1.5}
          strokeLinejoin="round"
        />
      )}
      {token.bibColor && (
        <circle cx={cx} cy={cy} r={TOKEN_RADIUS + 4} fill="none" stroke={token.bibColor} strokeWidth={4} />
      )}
      <circle cx={cx} cy={cy} r={TOKEN_RADIUS} fill={token.color || config.color} stroke="#fff" strokeWidth={2} />
      <text
        x={cx}
        y={cy}
        textAnchor="middle"
        dominantBaseline="central"
        fill="#fff"
        fontSize={11}
        fontWeight={700}
      >
        {token.label}
      </text>
      {(token.name || token.position) && (
        <text
          x={cx}
          y={cy + TOKEN_RADIUS + 11}
          textAnchor="middle"
          fill="#fff"
          stroke="#212121"
          strokeWidth={3}
          strokeLinejoin="round"
          paintOrder="stroke"
          fontSize={11}
          fontWeight={700}
        >
          {[token.position, token.name].filter(Boolean).join(' · ')}
        </text>
      )}
      {selected && (
        <circle
          cx={cx}
          cy={cy}
          r={TOKEN_RADIUS + 5}
          fill="none"
          stroke="#212121"
          strokeDasharray="3 2"
        />
      )}
    </g>
  );
});

function zoneFillProps(zone) {
  const style = zone.style || 'solid';
  if (style === 'outline') return { fill: 'none' };
  if (style === 'hatch') return { fill: 'url(#zone-hatch)', style: { color: zone.color } };
  return { fill: zone.color, fillOpacity: 0.22 };
}

export const ZoneShape = memo(({ zone, dims, selected }) => {
  const strokeWidth = selected ? 3 : 2;
  const strokeDasharray = selected ? undefined : '4 3';
  const fillProps = zoneFillProps(zone);

  if (zone.type === 'zone_rect') {
    const p = toViewBox({ x: zone.x, y: zone.y }, dims);
    const w = (zone.w / 100) * dims.width;
    const h = (zone.h / 100) * dims.height;
    return (
      <rect
        x={p.x}
        y={p.y}
        width={w}
        height={h}
        stroke={zone.color}
        strokeWidth={strokeWidth}
        strokeDasharray={strokeDasharray}
        {...fillProps}
      />
    );
  }

  if (zone.type === 'zone_polygon') {
    const points = zone.points.map((point) => {
      const p = toViewBox(point, dims);
      return `${p.x},${p.y}`;
    });
    return (
      <polygon
        points={points.join(' ')}
        stroke={zone.color}
        strokeWidth={strokeWidth}
        strokeDasharray={strokeDasharray}
        strokeLinejoin="round"
        {...fillProps}
      />
    );
  }

  const c = toViewBox({ x: zone.x, y: zone.y }, dims);
  const r = (zone.r / 100) * dims.width;
  return (
    <circle
      cx={c.x}
      cy={c.y}
      r={r}
      stroke={zone.color}
      strokeWidth={strokeWidth}
      strokeDasharray={strokeDasharray}
      {...fillProps}
    />
  );
});

function LineLabel({ at, text }) {
  return (
    <>
      <rect
        x={at.x - text.length * 3.4 - 4}
        y={at.y - 9}
        width={text.length * 6.8 + 8}
        height={15}
        rx={3}
        fill="rgba(255,255,255,0.92)"
      />
      <text
        x={at.x}
        y={at.y + 1}
        textAnchor="middle"
        dominantBaseline="central"
        fontSize={10}
        fontWeight={700}
        fill="#212121"
      >
        {text}
      </text>
    </>
  );
}

function LineNumber({ at, number, color }) {
  return (
    <>
      <circle cx={at.x} cy={at.y} r={9} fill="#fff" stroke={color} strokeWidth={2} />
      <text
        x={at.x}
        y={at.y + 0.5}
        textAnchor="middle"
        dominantBaseline="central"
        fontSize={11}
        fontWeight={700}
        fill="#212121"
      >
        {number}
      </text>
    </>
  );
}

export const DrawingShape = memo(({ drawing, dims, selected }) => {
  const d = pathFromPoints(drawing.points, dims);
  return (
    <g>
      <path d={d} fill="none" stroke="transparent" strokeWidth={14} strokeLinecap="round" strokeLinejoin="round" />
      <path
        d={d}
        fill="none"
        stroke={selected ? '#fff' : dims.dark && drawing.color === '#212121' ? '#ffffff' : drawing.color}
        strokeWidth={selected ? 4.5 : 2.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </g>
  );
});

// The head grows less than the line.
const headSize = (width) => (width <= 2.5 ? width : 2.5 + (width - 2.5) * 0.3);

const HEAD = { triangle: 'M -6 -4 L 2 0 L -6 4 Z', bar: 'M 0 -5 V 5' };

// `arrow` comes with its ends already in place (see resolveLinks).
export const ArrowShape = memo(({ arrow, dims, selected }) => {
  const config = ARROW_MAP[arrow.type];
  const curve = arrowCurve(arrow, dims);
  const d = config.zigzag ? zigzagPath(curve) : curvePath(curve);
  const own = arrow.color || (dims.dark && config.color === '#212121' ? '#ffffff' : config.color);

  if (arrow.type === 'measure') {
    const { start: p1, end: p2 } = curve;
    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const len = Math.hypot(dx, dy) || 1;
    const nx = (-dy / len) * 5;
    const ny = (dx / len) * 5;
    const label = `${(len * dims.metersPerUnit).toFixed(1)} m`;
    const color = selected ? '#fff' : own;
    return (
      <g>
        <path d={d} fill="none" stroke="transparent" strokeWidth={14} />
        <path d={d} fill="none" stroke={color} strokeWidth={selected ? 3 : 2} strokeDasharray={config.dash} />
        <line x1={p1.x - nx} y1={p1.y - ny} x2={p1.x + nx} y2={p1.y + ny} stroke={color} strokeWidth={2} />
        <line x1={p2.x - nx} y1={p2.y - ny} x2={p2.x + nx} y2={p2.y + ny} stroke={color} strokeWidth={2} />
        <LineLabel at={curveMiddle(curve)} text={label} />
      </g>
    );
  }

  const width = arrow.width || config.width || 2.5;
  const drawn = selected ? width + 2 : width;
  const head = config.head || 'triangle';
  return (
    <g>
      <path d={d} fill="none" stroke="transparent" strokeWidth={14} />
      <path
        d={d}
        fill="none"
        stroke={selected ? '#fff' : own}
        strokeWidth={drawn}
        strokeDasharray={config.dash}
        strokeLinecap={arrow.type === 'air_pass' ? 'round' : undefined}
      />
      {head !== 'none' && (
        <path
          d={HEAD[head]}
          transform={`translate(${curve.end.x} ${curve.end.y}) rotate(${endAngle(curve)}) scale(${headSize(drawn)})`}
          fill={head === 'triangle' ? own : 'none'}
          stroke={head === 'bar' ? own : 'none'}
          strokeWidth={1.4}
        />
      )}
      {!!arrow.number && <LineNumber at={curveMiddle(curve)} number={arrow.number} color={own} />}
    </g>
  );
});
