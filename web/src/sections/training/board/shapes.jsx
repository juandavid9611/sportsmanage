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
  coverShadowPath,
} from './geometry';

// ----------------------------------------------------------------------
// Memoized: while one piece is dragged, the rest of the board keeps its drawing.

const GOAL_WIDTH = { mini_goal: 28, goal_f7: 40, goal_f11: 52 };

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
    return (
      <g>
        <rect x={cx - 11} y={cy + 6} width={22} height={5} rx={2} fill="#e65100" stroke="#fff" strokeWidth={1} />
        <path
          d={`M ${cx - 2} ${cy - 11} H ${cx + 2} L ${cx + 8} ${cy + 7} H ${cx - 8} Z`}
          fill={config.color}
          strokeLinejoin="round"
        />
        <path d={`M ${cx - 4} ${cy - 5} H ${cx + 4} L ${cx + 5.7} ${cy} H ${cx - 5.7} Z`} fill="#fff" />
        {selected && <circle cx={cx} cy={cy} r={16} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (token.type === 'ball') {
    const r = BALL_RADIUS;
    const at = (degrees, part) => {
      const angle = (degrees * Math.PI) / 180;
      return `${cx + r * part * Math.cos(angle)} ${cy + r * part * Math.sin(angle)}`;
    };
    const sides = [0, 1, 2, 3, 4].map((i) => -90 + i * 72);
    return (
      <g>
        <ellipse cx={cx + 1} cy={cy + r * 0.85} rx={r * 0.9} ry={r * 0.35} fill="#000" fillOpacity={0.25} />
        <circle cx={cx} cy={cy} r={r} fill="#fff" />
        <path
          d={`M ${sides.map((side) => at(side, 0.36)).join(' L ')} Z`}
          fill="#212121"
        />
        {sides.map((side) => (
          <g key={side}>
            {/* The patch at the edge, seen from the side, and the seams that join them. */}
            <path
              d={`M ${at(side - 21, 1)} L ${at(side - 15, 0.76)} L ${at(side + 15, 0.76)} L ${at(side + 21, 1)} A ${r} ${r} 0 0 0 ${at(side - 21, 1)} Z`}
              fill="#212121"
            />
            <path
              d={`M ${at(side, 0.36)} L ${at(side, 0.76)} M ${at(side + 15, 0.76)} L ${at(side + 57, 0.76)}`}
              fill="none"
              stroke="#616161"
              strokeWidth={r * 0.08}
            />
          </g>
        ))}
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="#212121" strokeWidth={r * 0.1} />
        {selected && <circle cx={cx} cy={cy} r={r + 5} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (token.type === 'hurdle') {
    return (
      <g>
        <path
          d={`M ${cx - 16} ${cy + 9} H ${cx - 8} M ${cx + 8} ${cy + 9} H ${cx + 16}`}
          stroke="#37474f"
          strokeWidth={3}
          strokeLinecap="round"
        />
        <path
          d={`M ${cx - 12} ${cy + 8} V ${cy - 5} Q ${cx - 12} ${cy - 8} ${cx - 9} ${cy - 8} H ${cx + 9} Q ${cx + 12} ${cy - 8} ${cx + 12} ${cy - 5} V ${cy + 8}`}
          fill="none"
          stroke={config.color}
          strokeWidth={4}
        />
        <path d={`M ${cx - 5} ${cy - 8} H ${cx + 5}`} stroke="#fff" strokeWidth={4} />
        {selected && <circle cx={cx} cy={cy} r={20} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (token.type === 'pole') {
    return (
      <g>
        <ellipse cx={cx} cy={cy + 10} rx={7} ry={3} fill="#37474f" stroke="#fff" strokeWidth={1} />
        <line x1={cx} y1={cy + 10} x2={cx} y2={cy - 13} stroke={config.color} strokeWidth={4} strokeLinecap="round" />
        <line x1={cx} y1={cy + 6} x2={cx} y2={cy - 11} stroke="#d32f2f" strokeWidth={4} strokeDasharray="4 4" />
        {selected && <circle cx={cx} cy={cy} r={16} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (token.type === 'ladder') {
    const w = 38;
    const h = 14;
    const rungs = Array.from({ length: 6 }, (_, i) => cx - w / 2 + 1.5 + ((w - 3) / 5) * i);
    return (
      <g>
        <rect x={cx - w / 2} y={cy - h / 2} width={w} height={h} fill="#000" fillOpacity={0.15} />
        {rungs.map((x) => (
          <line key={x} x1={x} y1={cy - h / 2} x2={x} y2={cy + h / 2} stroke={config.color} strokeWidth={2.5} />
        ))}
        <path
          d={`M ${cx - w / 2} ${cy - h / 2} H ${cx + w / 2} M ${cx - w / 2} ${cy + h / 2} H ${cx + w / 2}`}
          stroke="#fff"
          strokeWidth={2}
          strokeLinecap="round"
        />
        {selected && <circle cx={cx} cy={cy} r={23} fill="none" stroke="#212121" strokeDasharray="3 2" />}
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
    const w = 32;
    const h = 17;
    return (
      <g>
        <rect x={cx - w / 2} y={cy - h / 2} width={w} height={h} rx={3} fill={config.color} stroke="#fff" strokeWidth={1.5} />
        <path
          d={`M ${cx - w / 6} ${cy - h / 2} V ${cy + h / 2} M ${cx + w / 6} ${cy - h / 2} V ${cy + h / 2}`}
          stroke="#fff"
          strokeOpacity={0.6}
          strokeWidth={1}
        />
        {selected && <circle cx={cx} cy={cy} r={21} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (token.type === 'dummy') {
    return (
      <g>
        <path d={`M ${cx} ${cy + 9} V ${cy + 14} M ${cx - 7} ${cy + 14} H ${cx + 7}`} stroke="#37474f" strokeWidth={3} strokeLinecap="round" />
        <path
          d={`M ${cx - 9} ${cy + 1} Q ${cx - 9} ${cy - 5} ${cx - 3} ${cy - 5} H ${cx + 3} Q ${cx + 9} ${cy - 5} ${cx + 9} ${cy + 1} L ${cx + 6} ${cy + 10} H ${cx - 6} Z`}
          fill={config.color}
          stroke="#fff"
          strokeWidth={1.2}
          strokeLinejoin="round"
        />
        <circle cx={cx} cy={cy - 10} r={5} fill={config.color} stroke="#fff" strokeWidth={1.2} />
        {selected && <circle cx={cx} cy={cy} r={19} fill="none" stroke="#212121" strokeDasharray="3 2" />}
      </g>
    );
  }

  if (GOAL_WIDTH[token.type]) {
    const w = GOAL_WIDTH[token.type];
    const h = 14;
    const net = Array.from({ length: Math.round(w / 6) - 1 }, (_, i) => cx - w / 2 + ((i + 1) * w) / Math.round(w / 6));
    return (
      <g>
        <rect x={cx - w / 2} y={cy - h / 2} width={w} height={h} fill="rgba(255,255,255,0.18)" />
        <path
          d={`M ${cx - w / 2} ${cy - 2} H ${cx + w / 2} M ${cx - w / 2} ${cy + 3} H ${cx + w / 2}`}
          stroke="#cfd8dc"
          strokeWidth={0.8}
        />
        {net.map((x) => (
          <line key={x} x1={x} y1={cy - h / 2} x2={x} y2={cy + h / 2} stroke="#cfd8dc" strokeWidth={0.8} />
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
        <path
          d={`M ${cx - 12} ${cy + 5} L ${cx - 15} ${cy + 11} M ${cx + 12} ${cy + 5} L ${cx + 15} ${cy + 11}`}
          stroke="#37474f"
          strokeWidth={3}
          strokeLinecap="round"
        />
        <rect x={cx - 14} y={cy - 9} width={28} height={15} rx={2} fill="#fff" fillOpacity={0.25} />
        <path
          d={`M ${cx - 7} ${cy - 9} V ${cy + 6} M ${cx} ${cy - 9} V ${cy + 6} M ${cx + 7} ${cy - 9} V ${cy + 6} M ${cx - 14} ${cy - 4} H ${cx + 14} M ${cx - 14} ${cy + 1} H ${cx + 14}`}
          stroke="#fff"
          strokeWidth={0.9}
        />
        <rect x={cx - 14} y={cy - 9} width={28} height={15} rx={2} fill="none" stroke={config.color} strokeWidth={3} />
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
        <circle cx={cx} cy={cy} r={TOKEN_RADIUS + 3} fill="none" stroke={token.bibColor} strokeWidth={3} />
      )}
      <circle cx={cx} cy={cy} r={TOKEN_RADIUS} fill={token.color || config.color} stroke="#fff" strokeWidth={2} />
      <text
        x={cx}
        y={cy}
        textAnchor="middle"
        dominantBaseline="central"
        fill="#fff"
        fontSize={token.label?.length > 2 ? 7 : 9}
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

// One per colour: a pattern does not take the colour of what it fills.
const hatchId = (color) => `zone-hatch-${color.replace(/\W/g, '')}`;

function zoneFillProps(zone) {
  const style = zone.style || 'solid';
  if (style === 'outline') return { fill: 'none' };
  if (style === 'hatch') return { fill: `url(#${hatchId(zone.color)})` };
  return { fill: zone.color, fillOpacity: 0.22 };
}

function ZoneOutline({ zone, dims, selected }) {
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
}

export const ZoneShape = memo(({ zone, dims, selected }) => (
  <>
    {zone.style === 'hatch' && (
      <defs>
        <pattern
          id={hatchId(zone.color)}
          width={6}
          height={6}
          patternUnits="userSpaceOnUse"
          patternTransform="rotate(45)"
        >
          <line x1={0} y1={0} x2={0} y2={6} stroke={zone.color} strokeWidth={2} />
        </pattern>
      </defs>
    )}
    <ZoneOutline zone={zone} dims={dims} selected={selected} />
  </>
));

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
