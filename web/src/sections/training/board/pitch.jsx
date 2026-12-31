import { PITCH } from './config';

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
