// Starting points for the game model, to be adjusted by each coach. Original texts.
const MODELS = [
  {
    id: 'possession',
    system: '4-3-3',
    es: {
      name: 'Tener el balón',
      principles: {
        attack:
          'Salir jugando desde el arquero. Dar siempre dos opciones de pase al que tiene el balón. Abrir la cancha y llegar con gente al área.',
        toDefense: 'El más cercano aprieta de una; los demás cierran los pases por el centro.',
        defense: 'Defender lejos de nuestro arco, con las líneas juntas.',
        toAttack: 'Primer pase seguro para sacar el balón de la zona y volver a ordenarnos.',
        setPieceFor: 'Jugada corta para buscar superioridad y centro al segundo palo.',
        setPieceAgainst: 'Zona en el área pequeña y tres marcas a los mejores cabeceadores.',
      },
      objectives: [
        [
          'tactical',
          'Salir jugando ante rivales que presionan arriba',
          'Salidas que pasan la mitad de la cancha',
          '6 de cada 10',
        ],
        [
          'technical',
          'Controlar orientado antes de pasar',
          'Controles hacia adelante en juego reducido',
          '7 de cada 10',
        ],
        [
          'social',
          'Que todos pidan el balón, también después de un error',
          'Observación del cuerpo técnico',
          'Todo el grupo',
        ],
      ],
    },
    en: {
      name: 'Keep the ball',
      principles: {
        attack:
          'Play out from the goalkeeper. Always give two passing options to the player on the ball. Open the pitch and bring players into the box.',
        toDefense:
          'The nearest player presses at once; the others close the passes through the middle.',
        defense: 'Defend far from our goal, with the lines close together.',
        toAttack: 'A safe first pass to take the ball out of the area, then get organised again.',
        setPieceFor: 'Short routine to find an extra player and a cross to the far post.',
        setPieceAgainst: 'Zone in the six-yard box and three markers on their best headers.',
      },
      objectives: [
        [
          'tactical',
          'Play out against teams that press high',
          'Build-ups that cross the halfway line',
          '6 out of 10',
        ],
        [
          'technical',
          'Open up with the first touch before passing',
          'Forward first touches in small-sided games',
          '7 out of 10',
        ],
        [
          'social',
          'Everybody asks for the ball, also after a mistake',
          'Observed by the staff',
          'The whole group',
        ],
      ],
    },
  },
  {
    id: 'balanced',
    system: '4-4-2',
    es: {
      name: 'Orden y equilibrio',
      principles: {
        attack:
          'Alternar juego corto y largo según el espacio. Atacar por las bandas y llegar con cuatro al área.',
        toDefense: 'Frenar el avance, y volver todos detrás del balón.',
        defense: 'Bloque medio, compacto. Llevar al rival hacia la banda y robar allí.',
        toAttack: 'Mirar primero adelante; si no hay ventaja, conservar.',
        setPieceFor: 'Dos jugadas ensayadas: al primer palo y al borde del área.',
        setPieceAgainst: 'Marca individual y un jugador en cada palo.',
      },
      objectives: [
        [
          'tactical',
          'Mantener las líneas juntas al defender',
          'Distancia entre defensas y delanteros',
          'Menos de 35 metros',
        ],
        [
          'physical',
          'Repetir esfuerzos hasta el final del partido',
          'Goles recibidos en los últimos 15 minutos',
          'Menos que la temporada pasada',
        ],
        [
          'psychological',
          'Mantener la calma cuando el partido se complica',
          'Tarjetas por protestar',
          'Ninguna',
        ],
      ],
    },
    en: {
      name: 'Order and balance',
      principles: {
        attack:
          'Mix short and long play depending on the space. Attack down the wings and arrive with four in the box.',
        toDefense: 'Slow the attack down, and everybody back behind the ball.',
        defense: 'Compact middle block. Take the rival to the wing and win the ball there.',
        toAttack: 'Look forward first; with no advantage, keep the ball.',
        setPieceFor: 'Two rehearsed routines: near post and edge of the box.',
        setPieceAgainst: 'Man-marking and one player on each post.',
      },
      objectives: [
        [
          'tactical',
          'Keep the lines close when defending',
          'Distance between defenders and strikers',
          'Under 35 metres',
        ],
        [
          'physical',
          'Repeat efforts until the end of the match',
          'Goals conceded in the last 15 minutes',
          'Fewer than last season',
        ],
        ['psychological', 'Stay calm when the match gets difficult', 'Cards for dissent', 'None'],
      ],
    },
  },
  {
    id: 'direct',
    system: '4-2-3-1',
    es: {
      name: 'Recuperar y atacar rápido',
      principles: {
        attack:
          'Pocos toques y siempre hacia adelante. Buscar la espalda de los defensas y la segunda jugada.',
        toDefense: 'Presionar todos durante cinco segundos; si no se recupera, replegar.',
        defense: 'Presión alta con una señal común: pase atrás o mal control del rival.',
        toAttack: 'Atacar el espacio en menos de diez segundos, con tres corredores.',
        setPieceFor: 'Saque de banda largo y ataque a los rebotes.',
        setPieceAgainst: 'Dejar dos jugadores arriba para salir rápido.',
      },
      objectives: [
        [
          'tactical',
          'Terminar en remate después de recuperar',
          'Remates antes de diez segundos',
          '4 por partido',
        ],
        [
          'physical',
          'Mejorar la velocidad en distancias cortas',
          'Tiempo en 20 metros',
          'Bajar 2 % en la temporada',
        ],
        [
          'social',
          'Presionar juntos, sin reclamos entre compañeros',
          'Observación del cuerpo técnico',
          'En cada partido',
        ],
      ],
    },
    en: {
      name: 'Win it and attack fast',
      principles: {
        attack:
          'Few touches and always forward. Look for the space behind the defence and the second ball.',
        toDefense: 'Everybody presses for five seconds; if the ball is not won, drop back.',
        defense: 'High press with a common trigger: a back pass or a bad touch by the rival.',
        toAttack: 'Attack the space in under ten seconds, with three runners.',
        setPieceFor: 'Long throw-in and attack the rebounds.',
        setPieceAgainst: 'Leave two players up front to break fast.',
      },
      objectives: [
        [
          'tactical',
          'Finish with a shot after winning the ball',
          'Shots in under ten seconds',
          '4 per match',
        ],
        [
          'physical',
          'Improve speed over short distances',
          'Time over 20 metres',
          '2% lower by the end of the season',
        ],
        [
          'social',
          'Press together, without blaming teammates',
          'Observed by the staff',
          'In every match',
        ],
      ],
    },
  },
];

export const gameModels = (language) =>
  MODELS.map(({ id, system, ...texts }) => ({
    id,
    system,
    ...(language?.startsWith('en') ? texts.en : texts.es),
  }));
