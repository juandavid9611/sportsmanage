const MOCK_ID = 'ORDER123456';

// ----------------------------------------------------------------------

const ROOTS = {
  AUTH: '/auth',
  DASHBOARD: '/dashboard',
};

// ----------------------------------------------------------------------

export const paths = {
  faqs: '/faqs',
  // PORTAL DE ALIADOS (empresas con convenio: tiendas y fisioterapia)
  partnerPortal: {
    root: '/aliados',
    login: '/aliados/login',
    products: '/aliados/productos',
    orders: '/aliados/pedidos',
  },
  // INVITATION
  invitation: {
    accept: (token) => `/invite/${token}`,
  },
  // PUBLIC
  publicTournaments: {
    root: '/tournaments',
    detail: (id) => `/tournaments/${id}`,
    match: (id, matchId) => `/tournaments/${id}/matches/${matchId}`,
  },
  // AUTH
  auth: {
    amplify: {
      signIn: `${ROOTS.AUTH}/amplify/sign-in`,
      verify: `${ROOTS.AUTH}/amplify/verify`,
      signUp: `${ROOTS.AUTH}/amplify/sign-up`,
      updatePassword: `${ROOTS.AUTH}/amplify/update-password`,
      resetPassword: `${ROOTS.AUTH}/amplify/reset-password`,
    },
  },
  // DASHBOARD
  dashboard: {
    root: ROOTS.DASHBOARD,
    analytics: {
      overview: `${ROOTS.DASHBOARD}/analytics`,
      top: `${ROOTS.DASHBOARD}/analytics/top`,
      lateArrives: `${ROOTS.DASHBOARD}/analytics/late-arrives`,
    },
    clubTournaments: `${ROOTS.DASHBOARD}/club-tournaments`,
    playerCard: `${ROOTS.DASHBOARD}/carnet`,
    // Sporting career ("Trayectoria"): own, or a person's (admins and their coaches).
    career: {
      root: `${ROOTS.DASHBOARD}/career`,
      user: (id) => `${ROOTS.DASHBOARD}/career/${id}`,
    },
    calendar: `${ROOTS.DASHBOARD}/calendar`,
    // Club events (trainings, matches, other): the list shows the matches; details and edit any event.
    events: {
      root: `${ROOTS.DASHBOARD}/events`,
      new: `${ROOTS.DASHBOARD}/events/new`,
      details: (id) => `${ROOTS.DASHBOARD}/events/${id}`,
      edit: (id) => `${ROOTS.DASHBOARD}/events/${id}/edit`,
    },
    admin: {
      user: {
        list: `${ROOTS.DASHBOARD}/user`,
        edit: (id) => `${ROOTS.DASHBOARD}/user/${id}/edit`,
      },
      invoice: {
        root: `${ROOTS.DASHBOARD}/invoice`,
        new: `${ROOTS.DASHBOARD}/invoice/new`,
        edit: (id) => `${ROOTS.DASHBOARD}/invoice/${id}/edit`,
      },
    },
    user: {
      ownEdit: (id) => `${ROOTS.DASHBOARD}/user/${id}/own-edit`,
      invoice: {
        invoiceList: `${ROOTS.DASHBOARD}/invoice/user-list`,
      },
    },
    product: {
      root: `${ROOTS.DASHBOARD}/product`,
      new: `${ROOTS.DASHBOARD}/product/new`,
      checkout: `${ROOTS.DASHBOARD}/product/checkout`,
      details: (id) => `${ROOTS.DASHBOARD}/product/${id}`,
      edit: (id) => `${ROOTS.DASHBOARD}/product/${id}/edit`,
    },
    shop: {
      root: `${ROOTS.DASHBOARD}/shop`,
      checkout: `${ROOTS.DASHBOARD}/shop/checkout`,
      details: (id) => `${ROOTS.DASHBOARD}/shop/${id}`,
    },
    order: {
      root: `${ROOTS.DASHBOARD}/order`,
      details: (id) => `${ROOTS.DASHBOARD}/order/${id}`,
      demo: {
        details: `${ROOTS.DASHBOARD}/order/${MOCK_ID}`,
      },
    },
    fileManager: `${ROOTS.DASHBOARD}/file-manager`,
    attendance: {
      root: `${ROOTS.DASHBOARD}/attendance`,
      votation: {
        new: `${ROOTS.DASHBOARD}/attendance/votation/new`,
        detail: (id) => `${ROOTS.DASHBOARD}/attendance/votation/${id}`,
      },
    },
    votaciones: {
      root: `${ROOTS.DASHBOARD}/votaciones`,
      new: `${ROOTS.DASHBOARD}/votaciones/new`,
      detail: (id) => `${ROOTS.DASHBOARD}/votaciones/${id}`,
    },
    guide: `${ROOTS.DASHBOARD}/guide`,
    tournament: {
      root: `${ROOTS.DASHBOARD}/tournament`,
      new: `${ROOTS.DASHBOARD}/tournament/new`,
      details: (id) => `${ROOTS.DASHBOARD}/tournament/${id}`,
      edit: (id) => `${ROOTS.DASHBOARD}/tournament/${id}/edit`,
      matches: (id) => `${ROOTS.DASHBOARD}/tournament/${id}/matches`,
      matchDetail: (tournamentId, matchId) =>
        `${ROOTS.DASHBOARD}/tournament/${tournamentId}/matches/${matchId}`,
    },
    teamOwner: {
      root: `${ROOTS.DASHBOARD}/team-owner`,
    },
    partners: {
      root: `${ROOTS.DASHBOARD}/aliados`,
      prices: `${ROOTS.DASHBOARD}/aliados/precios`,
      orders: `${ROOTS.DASHBOARD}/aliados/pedidos`,
      settlements: `${ROOTS.DASHBOARD}/aliados/cuentas`,
    },
    benefits: {
      root: `${ROOTS.DASHBOARD}/beneficios`,
      myOrders: `${ROOTS.DASHBOARD}/beneficios/mis-pedidos`,
    },
    trainingSessions: {
      root: `${ROOTS.DASHBOARD}/training-sessions`,
      list: `${ROOTS.DASHBOARD}/training-sessions`,
      week: `${ROOTS.DASHBOARD}/training-sessions/week`,
      inbox: `${ROOTS.DASHBOARD}/training-sessions/inbox`,
      overview: `${ROOTS.DASHBOARD}/training-sessions/overview`,
      library: `${ROOTS.DASHBOARD}/training-sessions/library`,
      season: `${ROOTS.DASHBOARD}/training-sessions/season`,
      newSeason: `${ROOTS.DASHBOARD}/training-sessions/season/new`,
      seasonDetails: (id) => `${ROOTS.DASHBOARD}/training-sessions/season/${id}`,
      editSeason: (id) => `${ROOTS.DASHBOARD}/training-sessions/season/${id}/edit`,
      mesocycle: (id, mesocycleId) => `${ROOTS.DASHBOARD}/training-sessions/season/${id}/mesocycles/${mesocycleId}`,
      newTask: `${ROOTS.DASHBOARD}/training-sessions/library/new`,
      task: (id) => `${ROOTS.DASHBOARD}/training-sessions/library/${id}`,
      editTask: (id) => `${ROOTS.DASHBOARD}/training-sessions/library/${id}/edit`,
      new: `${ROOTS.DASHBOARD}/training-sessions/new`,
      details: (id) => `${ROOTS.DASHBOARD}/training-sessions/${id}`,
      edit: (id) => `${ROOTS.DASHBOARD}/training-sessions/${id}/edit`,
      field: (id) => `${ROOTS.DASHBOARD}/training-sessions/${id}/field`,
    },
    finanzas: {
      root: `${ROOTS.DASHBOARD}/finanzas`,
      list: `${ROOTS.DASHBOARD}/finanzas`,
      new: `${ROOTS.DASHBOARD}/finanzas/new`,
      details: (id) => `${ROOTS.DASHBOARD}/finanzas/${id}`,
      edit: (id) => `${ROOTS.DASHBOARD}/finanzas/${id}/edit`,
      accounts: `${ROOTS.DASHBOARD}/finanzas/accounts`,
      incomes: `${ROOTS.DASHBOARD}/finanzas/ingresos`,
      movements: `${ROOTS.DASHBOARD}/finanzas/movimientos`,
      summary: `${ROOTS.DASHBOARD}/finanzas/summary`,
      budget: `${ROOTS.DASHBOARD}/finanzas/budget`,
      tournaments: `${ROOTS.DASHBOARD}/finanzas/torneos`,
      tournament: (id) => `${ROOTS.DASHBOARD}/finanzas/torneos/${id}`,
    },
  },
};
