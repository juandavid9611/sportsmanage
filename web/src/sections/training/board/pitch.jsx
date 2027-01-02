import { memo } from 'react';

import { PITCH } from './config';
import { FORMATS, pitchLayout, divisionLines } from './pitches';

// ----------------------------------------------------------------------

export function PitchBackground({ mode }) {
  const { width, height } = PITCH[mode];
  const stroke = 'rgba(255,255,255,0.75)';
  const stripes = [];
  const stripeCount = 8;
  const stripeWidth = width / stripeCount;
  for (let i = 0; i < stripeCount; i += 1) {
    stripes.push(
      <rect
        key={i}
        x={i * stripeWidth}
        y={0}
        width={stripeWidth}
        height={height}
        fill={i % 2 === 0 ? '#2e7d32' : '#33862f'}
      />
    );
  }

  const boxWidth = width * 0.16;
  const boxHeight = height * 0.42;
  const goalAreaWidth = width * 0.06;
  const goalAreaHeight = height * 0.2;
  const goalDepth = width * 0.012;
  const goalHeight = height * 0.09;

  return (
    <g>
      {stripes}
      <rect x={0} y={0} width={width} height={height} fill="none" stroke={stroke} strokeWidth={2} />

      {mode === 'full' && (
        <>
          <line x1={width / 2} y1={0} x2={width / 2} y2={height} stroke={stroke} strokeWidth={2} />
          <circle
            cx={width / 2}
            cy={height / 2}
            r={height * 0.13}
            fill="none"
            stroke={stroke}
            strokeWidth={2}
          />
          <circle cx={width / 2} cy={height / 2} r={2.5} fill={stroke} />
        </>
      )}

      <rect
        x={0}
        y={height / 2 - boxHeight / 2}
        width={boxWidth}
        height={boxHeight}
        fill="none"
        stroke={stroke}
        strokeWidth={2}
      />
      <rect
        x={0}
        y={height / 2 - goalAreaHeight / 2}
        width={goalAreaWidth}
        height={goalAreaHeight}
        fill="none"
        stroke={stroke}
        strokeWidth={2}
      />
      <rect
        x={-goalDepth}
        y={height / 2 - goalHeight / 2}
        width={goalDepth}
        height={goalHeight}
        fill="none"
        stroke={stroke}
        strokeWidth={3}
      />

      {mode === 'full' && (
        <>
          <rect
            x={width - boxWidth}
            y={height / 2 - boxHeight / 2}
            width={boxWidth}
            height={boxHeight}
            fill="none"
            stroke={stroke}
            strokeWidth={2}
          />
          <rect
            x={width - goalAreaWidth}
            y={height / 2 - goalAreaHeight / 2}
            width={goalAreaWidth}
            height={goalAreaHeight}
            fill="none"
            stroke={stroke}
            strokeWidth={2}
          />
          <rect
            x={width}
            y={height / 2 - goalHeight / 2}
            width={goalDepth}
            height={goalHeight}
            fill="none"
            stroke={stroke}
            strokeWidth={3}
          />
        </>
      )}

      {mode === 'half' && (
        <>
          <rect
            x={width - boxWidth}
            y={height / 2 - boxHeight / 2}
            width={boxWidth}
            height={boxHeight}
            fill="none"
            stroke={stroke}
            strokeWidth={2}
          />
          <rect
            x={width - goalAreaWidth}
            y={height / 2 - goalAreaHeight / 2}
            width={goalAreaWidth}
            height={goalAreaHeight}
            fill="none"
            stroke={stroke}
            strokeWidth={2}
          />
          <rect
            x={width}
            y={height / 2 - goalHeight / 2}
            width={goalDepth}
            height={goalHeight}
            fill="none"
            stroke={stroke}
            strokeWidth={3}
          />
          <path
            d={`M 0 ${height / 2 - height * 0.13} A ${height * 0.13} ${height * 0.13} 0 0 1 0 ${height / 2 + height * 0.13}`}
            fill="none"
            stroke={stroke}
            strokeWidth={2}
          />
        </>
      )}
    </g>
  );
}

// ----------------------------------------------------------------------

const LOOK = {
  grass: { ground: '#2e7d32', stripe: '#33862f', line: 'rgba(255,255,255,0.85)', division: 'rgba(255,255,255,0.55)' },
  board: { ground: '#263238', stripe: '#263238', line: 'rgba(255,255,255,0.75)', division: 'rgba(255,255,255,0.4)' },
  white: { ground: '#ffffff', stripe: '#ffffff', line: '#546e7a', division: '#90a4ae' },
};

const STRIPES = 16;

// The lines of one end of the field, seen from its goal line at x = 0.
function Goal({ format, width }) {
  const { box, goalArea, goal, arcs, circle, spot, length } = format;
  const middle = width / 2;
  const area = ([depth, across]) => <rect x={0} y={middle - across / 2} width={depth} height={across} />;
  const arc = box && spot + circle > box[0] ? Math.sqrt(circle ** 2 - (box[0] - spot) ** 2) : 0;
  return (
    <>
      {box && box[1] < width && area(box)}
      {goalArea && goalArea[1] < width && area(goalArea)}
      {arcs && (
        <path
          d={`M 0 ${middle - goal / 2 - arcs} A ${arcs} ${arcs} 0 0 1 ${arcs} ${middle - goal / 2} V ${middle + goal / 2} A ${arcs} ${arcs} 0 0 1 0 ${middle + goal / 2 + arcs}`}
        />
      )}
      {arc > 0 && <path d={`M ${box[0]} ${middle - arc} A ${circle} ${circle} 0 0 1 ${box[0]} ${middle + arc}`} />}
      <circle cx={spot} cy={middle} r={length * 0.002} />
      <rect x={-length * 0.018} y={middle - goal / 2} width={length * 0.018} height={goal} />
    </>
  );
}

// Everything is drawn in metres and laid out with one transform; a vertical board is the same field turned.
export const MeasuredPitch = memo(({ pitch }) => {
  const { dims, shown, scale, vertical } = pitchLayout(pitch);
  const { length, width, area, style } = pitch;
  const look = LOOK[style];
  const format = { ...FORMATS[pitch.format], length };
  const { xs, ys, labels } = divisionLines(pitch);
  const line = 2 / scale;
  const right = shown.x + shown.length;
  const transform = vertical
    ? `matrix(0 ${-scale} ${scale} 0 ${-shown.y * scale} ${right * scale})`
    : `matrix(${scale} 0 0 ${scale} ${-shown.x * scale} ${-shown.y * scale})`;
  // A smaller field than usual keeps its goal and circle, never larger than it.
  const circle = Math.min(format.circle, width / 3);

  return (
    <g>
      <rect x={0} y={0} width={dims.width} height={dims.height} fill={look.ground} />
      <g transform={transform}>
        {look.stripe !== look.ground &&
          Array.from({ length: STRIPES / 2 }, (_, i) => (
            <rect
              key={i}
              x={((2 * i + 1) * length) / STRIPES}
              y={shown.y}
              width={length / STRIPES}
              height={shown.width}
              fill={look.stripe}
            />
          ))}

        <g fill="none" stroke={look.division} strokeWidth={line * 0.75} strokeDasharray={`${line * 3} ${line * 3}`}>
          {xs.map((x) => (
            <line key={`x${x}`} x1={x} y1={0} x2={x} y2={width} />
          ))}
          {ys.map((y) => (
            <line key={`y${y}`} x1={0} y1={y} x2={length} y2={y} />
          ))}
        </g>

        <g fill="none" stroke={look.line} strokeWidth={line}>
          <rect x={0} y={0} width={length} height={width} />
          {area !== 'free' && (
            <>
              <line x1={length / 2} y1={0} x2={length / 2} y2={width} />
              <circle cx={length / 2} cy={width / 2} r={circle} />
              <Goal format={{ ...format, circle }} width={width} />
              <g transform={`translate(${length} 0) scale(-1 1)`}>
                <Goal format={{ ...format, circle }} width={width} />
              </g>
            </>
          )}
        </g>
      </g>

      {labels.map(({ x, y, text }) => {
        const px = vertical ? (y - shown.y) * scale : (x - shown.x) * scale;
        const py = vertical ? (right - x) * scale : (y - shown.y) * scale;
        const visible = px > 0 && py > 0 && px < dims.width && py < dims.height;
        return (
          visible && (
            <text
              key={text}
              x={px}
              y={py}
              fill={look.division}
              fontSize={26}
              fontWeight={700}
              textAnchor="middle"
              dominantBaseline="central"
            >
              {text}
            </text>
          )
        );
      })}
    </g>
  );
});
