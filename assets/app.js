const $ = (selector) => document.querySelector(selector);

let payloadUsingFallback = false;
let payloadFeedState = 'editorial';

const WINDOWS = [
  ['1h', '1 hour', 'intraday moves'],
  ['6h', '6 hours', 'intraday moves'],
  ['24h', '24 hours', 'daily moves'],
  ['7d', '7 days', 'weekly moves'],
  ['30d', '30 days', 'monthly moves'],
];

const WINDOW_ROUTES = {
  '1h': '/1h',
  '6h': '/6h',
  '24h': '/24h',
  '7d': '/7d',
  '30d': '/30d',
};

// The hero presents each official window independently. The continuation
// section below it keeps 1H and 6H together as one intraday reading.
const HOME_PRIMARY_WINDOW_GROUPS = [
  { key: '1h', label: '1 hour', subtitle: 'intraday moves', route: '/1h', windows: ['1h'] },
  { key: '6h', label: '6 hours', subtitle: 'intraday moves', route: '/6h', windows: ['6h'] },
  { key: '24h', label: '24 hours', subtitle: 'daily moves', route: '/24h', windows: ['24h'] },
  { key: '7d', label: '7 days', subtitle: 'weekly moves', route: '/7d', windows: ['7d'] },
  { key: '30d', label: '30 days', subtitle: 'monthly moves', route: '/30d', windows: ['30d'] },
];

const HOME_CONTINUATION_WINDOW_GROUPS = [
  { key: 'intraday', label: '1h / 6h', subtitle: 'intraday moves', route: '/1h', windows: ['1h', '6h'], showWindow: true },
  { key: '24h', label: '24 hours', subtitle: 'daily moves', route: '/24h', windows: ['24h'] },
  { key: '7d', label: '7 days', subtitle: 'weekly moves', route: '/7d', windows: ['7d'] },
  { key: '30d', label: '30 days', subtitle: 'monthly moves', route: '/30d', windows: ['30d'] },
];

const ICONS = {
  bitcoin: 'assets/logos/bitcoin.png',
  btc: 'assets/logos/bitcoin.png',
  ethereum: 'assets/logos/ethereum.png',
  eth: 'assets/logos/ethereum.png',
  solana: 'assets/logos/solana.svg',
  sol: 'assets/logos/solana.svg',
  gold: 'assets/logos/gold-bar-premium.svg',
  xau: 'assets/logos/gold-bar-premium.svg',
  silver: 'assets/logos/silver-bar-premium.svg',
  xag: 'assets/logos/silver-bar-premium.svg',
  wti: 'assets/logos/oil-drop-premium.svg',
  'wti oil': 'assets/logos/oil-drop-premium.svg',
  usoil: 'assets/logos/oil-drop-premium.svg',
  oil: 'assets/logos/oil-drop-premium.svg',
  's&p 500': 'assets/logos/sp500-premium.svg',
  's&p': 'assets/logos/sp500-premium.svg',
  sp500: 'assets/logos/sp500-premium.svg',
  spy: 'assets/logos/sp500-premium.svg',
  'natural gas': 'assets/logos/natural-gas-premium.svg',
  naturalgas: 'assets/logos/natural-gas-premium.svg',
  natgas: 'assets/logos/natural-gas-premium.svg',
  ng: 'assets/logos/natural-gas-premium.svg',
  xrp: 'assets/logos/xrp.png',
  doge: 'assets/logos/dogecoin.png',
  dogecoin: 'assets/logos/dogecoin.png',
  bnb: 'assets/logos/bnb.png',
  hype: 'assets/logos/hyperliquid.png',
  hyperliquid: 'assets/logos/hyperliquid.png',
  coin: 'assets/logos/coinbase.png',
  coinbase: 'assets/logos/coinbase.png',
  nvda: 'assets/logos/nvidia.png',
  nvidia: 'assets/logos/nvidia.png',
  tsla: 'assets/logos/tesla.png',
  tesla: 'assets/logos/tesla.png',
  aapl: 'assets/logos/apple.png',
  apple: 'assets/logos/apple.png',
  msft: 'assets/logos/microsoft.png',
  microsoft: 'assets/logos/microsoft.png',
  googl: 'assets/logos/google.png',
  google: 'assets/logos/google.png',
  amzn: 'assets/logos/amazon.png',
  amazon: 'assets/logos/amazon.png',
  meta: 'assets/logos/meta.png',
  hood: 'assets/logos/robinhood.png',
  robinhood: 'assets/logos/robinhood.png',
  abnb: 'assets/logos/airbnb.png',
  airbnb: 'assets/logos/airbnb.png',
};

const DEMO_CARDS = {
  '1h': [
    { headline: 'New Mexico Senate GOP odds jump from 3% to 18%', category: 'Politics', probability: 18, previousProbability: 3, deltaPoints: 15, volumeRaw: 8954, window: '1h', sourceUrl: 'https://polymarket.com/market/will-the-republicans-win-the-new-mexico-senate-race-in-2026' },
    { headline: 'Iran treaty-exit risk reprices after diplomatic pressure', category: 'World', probability: 42, previousProbability: 34, deltaPoints: 8, volumeRaw: 41200, window: '1h' },
    { headline: 'AI safety bill odds rise after committee chatter', category: 'Tech', probability: 31, previousProbability: 24, deltaPoints: 7, volumeRaw: 18500, window: '1h' },
  ],
  '6h': [
    { headline: 'OpenAI IPO timing odds slide after valuation repricing', category: 'Business', probability: 44, previousProbability: 57, deltaPoints: -13, volumeRaw: 127000, window: '6h' },
    { headline: 'Fed cut path softens as inflation market turns cautious', category: 'Macro', probability: 38, previousProbability: 49, deltaPoints: -11, volumeRaw: 91000, window: '6h' },
    { headline: 'France World Cup market holds favorite momentum', category: 'Sports', probability: 35, previousProbability: 27, deltaPoints: 8, volumeRaw: 3665371, window: '6h' },
  ],
  '24h': [
    { headline: 'Gold July target band surges on commodity repricing', category: 'Assets', probability: 34, previousProbability: 19, deltaPoints: 16, volumeRaw: 1652, window: '24h' },
    { headline: 'WTI downside band gains as oil traders hedge July risk', category: 'Assets', probability: 64, previousProbability: 75, deltaPoints: -11, volumeRaw: 18788, window: '24h' },
    { headline: 'Silver range odds jump as metals volatility widens', category: 'Assets', probability: 49, previousProbability: 27, deltaPoints: 22, volumeRaw: 3347, window: '24h' },
  ],
  '7d': [
    { headline: 'France World Cup odds reprice from 19% to 35%', category: 'Sports', probability: 35, previousProbability: 19, deltaPoints: 17, volumeRaw: 3665371, window: '7d', sourceUrl: 'https://polymarket.com/market/will-france-win-the-2026-fifa-world-cup-924' },
    { headline: 'S&P 500 July range tightens near $720-$730', category: 'Assets', probability: 59, previousProbability: 50, deltaPoints: 10, volumeRaw: 1595, window: '7d' },
    { headline: 'Bitcoin month-end band holds near six-figure target', category: 'Crypto', probability: 68, previousProbability: 61, deltaPoints: 7, volumeRaw: 59000, window: '7d' },
  ],
  '30d': [
    { headline: 'Fed 2026 hike odds rise from 33% to 53%', category: 'Economy', probability: 53, previousProbability: 33, deltaPoints: 20, volumeRaw: 196610, window: '30d', sourceUrl: 'https://polymarket.com/market/fed-rate-hike-in-2026' },
    { headline: 'Ethereum July price band shifts toward $3.2K-$3.6K', category: 'Crypto', probability: 58, previousProbability: 46, deltaPoints: 12, volumeRaw: 42800, window: '30d' },
    { headline: 'Gold range market keeps July upside risk alive', category: 'Assets', probability: 61, previousProbability: 44, deltaPoints: 17, volumeRaw: 32400, window: '30d' },
  ],
};

const DEMO_ASSETS = [
  { asset: 'Bitcoin', assetRange: '$104K-$112K by Jul 31', probability: 68, previousProbability: 61, deltaPoints: 7, sourceUrl: '#' },
  { asset: 'Gold', assetRange: '$4,300-$4,400 by Jul 31', probability: 61, previousProbability: 44, deltaPoints: 17, sourceUrl: '#' },
  { asset: 'WTI Oil', assetRange: '$60-$65 by Jul 31', probability: 55, previousProbability: 66, deltaPoints: -11, sourceUrl: '#' },
  { asset: 'Ethereum', assetRange: '$3.2K-$3.6K by Jul 31', probability: 58, previousProbability: 46, deltaPoints: 12, sourceUrl: '#' },
  { asset: 'Silver', assetRange: '$66-$68 by Jul 31', probability: 49, previousProbability: 27, deltaPoints: 22, sourceUrl: '#' },
  { asset: 'S&P 500', assetRange: '$720-$730 by Jul 31', probability: 59, previousProbability: 50, deltaPoints: 9, sourceUrl: '#' },
  { asset: 'Natural Gas', assetRange: '$3.10-$3.40 by Jul 31', probability: 47, previousProbability: 41, deltaPoints: 6, sourceUrl: '#' },
];

function escapeHtml(value = '') {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));
}

function safeHref(value = '') {
  const text = String(value || '').trim();
  if (!text || /^javascript:/i.test(text)) return '#';
  if (/^(https?:\/\/|\/|#|stories\/)/i.test(text)) return escapeHtml(text);
  return '#';
}

function number(value, fallback = 0) {
  const n = Number(String(value ?? '').replace(/[$,%]/g, '').replace(/,/g, ''));
  return Number.isFinite(n) ? n : fallback;
}

function pct(value) {
  return `${Math.round(number(value))}%`;
}

function money(value) {
  if (value == null || value === '') return '$0';
  const n = number(value);
  if (n >= 1_000_000_000) return `$${(n / 1_000_000_000).toFixed(1)}B`;
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `$${Math.round(n / 1_000)}K`;
  return `$${Math.round(n)}`;
}

function rawList(value) {
  return Array.isArray(value) ? value : [];
}

function rowsFromSection(section) {
  if (Array.isArray(section)) return section;
  if (Array.isArray(section?.items)) return section.items;
  if (Array.isArray(section?.rows)) return section.rows;
  if (Array.isArray(section?.markets)) return section.markets;
  return [];
}

function normalizeWindows(raw = {}) {
  const source = raw.windowSections || raw.windows || {};
  const sections = WINDOWS.reduce((out, [key]) => {
    out[key] = rowsFromSection(source[key] || source[key.toUpperCase()]);
    return out;
  }, {});
  // The backend owns the strongest public shelf for each contract. Keep that
  // same market-level de-duplication in the browser so a cached payload cannot
  // render the same market in multiple window columns.
  const windowItemKey = (item = {}) => String(item.marketId || item.market_id || sourceHref(item) || item.slug || '').trim().toLowerCase();
  const winners = new Map();
  for (const [windowKey] of WINDOWS) {
    for (const item of sections[windowKey] || []) {
      const identity = windowItemKey(item);
      if (!identity) continue;
      const strength = [
        Math.abs(delta(item)),
        number(item.relevantVolume || item.volumeWindowRaw || volumeValue(item)),
      ];
      const current = winners.get(identity);
      if (!current || strength[0] > current.strength[0] || (strength[0] === current.strength[0] && strength[1] > current.strength[1])) {
        winners.set(identity, { windowKey, strength });
      }
    }
  }
  for (const [windowKey] of WINDOWS) {
    sections[windowKey] = (sections[windowKey] || []).filter((item) => {
      const identity = windowItemKey(item);
      return !identity || winners.get(identity)?.windowKey === windowKey;
    });
  }
  return sections;
}

function windowRows(payload = {}) {
  return Object.values(payload.windows || {}).flatMap(rowsFromSection);
}

function rowsForWindow(payload = {}, windowKey = '') {
  return rowsFromSection((payload.windows || {})[windowKey]);
}

function unique(items = []) {
  const seen = new Set();
  return items.filter((item) => {
    const key = item?.surfaceDedupeKey || item?.slug || item?.signalId || item?.storyId || item?.marketId || item?.storyUrl || item?.sourceUrl || item?.headline || item?.question;
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

async function fetchJson(path) {
  try {
    const response = await fetch(`${path}?t=${Date.now()}`, { cache: 'no-store' });
    if (!response.ok) return null;
    return response.json();
  } catch (_) {
    return null;
  }
}

function mergeWindows(editorial = {}, fresh = {}) {
  const e = normalizeWindows(editorial);
  const f = normalizeWindows(fresh);
  return WINDOWS.reduce((out, [key]) => {
    out[key] = unique([...(f[key] || []), ...(e[key] || [])]);
    return out;
  }, {});
}

function mergePayloads(editorial = {}, fresh = {}) {
  if (!fresh || !Object.keys(fresh).length) return editorial || {};
  const merged = { ...(editorial || {}), ...fresh };
  merged.generatedAt = fresh.generatedAt || fresh.generated_at || editorial.generatedAt || editorial.generated_at;
  merged.windows = mergeWindows(editorial || {}, fresh || {});
  merged.windowSections = merged.windows;
  merged.signals = unique([
    ...(fresh.liveMoves || []),
    ...(fresh.signals || []),
    ...(editorial.signals || []),
    ...(editorial.breaking || []),
    ...(editorial.trending || []),
  ]);
  merged.ticker = unique([...(fresh.ticker || []), ...(fresh.liveMoves || []), ...(editorial.ticker || []), ...(editorial.marketTape || []), ...(editorial.signals || [])]);
  merged.assetOdds = editorial.assetOdds || editorial.assetPredictions || fresh.assetOdds || fresh.assetPredictions || [];
  merged.assetPredictions = merged.assetOdds;
  merged.certainTicker = editorial.certainTicker || fresh.certainTicker || editorial.certainNews || fresh.certainNews || [];
  merged.lead = editorial.lead || fresh.lead;
  merged.summary = fresh.summary || editorial.summary || {};
  return merged;
}

async function loadPayload() {
  payloadUsingFallback = false;
  payloadFeedState = 'editorial';

  const editorial = await fetchJson('/out/current/frontend/v2/home.json') || await fetchJson('/out/frontend/v2/home.json');
  if (editorial) return editorial;

  const legacy = await fetchJson('/out/current/data.json') || await fetchJson('/data.json');
  if (legacy) return legacy;

  payloadUsingFallback = true;
  return {};
}

function delta(item = {}) {
  if (item.deltaPoints != null) return number(item.deltaPoints);
  if (item.delta_points != null) return number(item.delta_points);
  if (item.delta != null) return number(item.delta);
  if (item.changePoints != null) return number(item.changePoints);
  if (item.change24h != null) return number(item.change24h);
  if (item.previousProbability != null && item.probability != null) return number(item.probability) - number(item.previousProbability);
  if (item.previous_probability != null && item.probability != null) return number(item.probability) - number(item.previous_probability);
  return 0;
}

function probabilityValue(item = {}) {
  return number(item.probability ?? item.currentProbability ?? item.current_probability ?? item.currentPrice ?? item.current_price ?? item.price);
}

function previousValue(item = {}) {
  if (item.previousProbability != null) return number(item.previousProbability);
  if (item.previous_probability != null) return number(item.previous_probability);
  if (item.beforeProbability != null) return number(item.beforeProbability);
  if (item.before_probability != null) return number(item.before_probability);
  return probabilityValue(item) - delta(item);
}

function volumeValue(item = {}) {
  return item.volumeWindowRaw ?? item.volume_window_raw ?? item.volumeRaw ?? item.volume_raw ?? item.volume24h ?? item.volume ?? item.volumeLabel ?? item.volumeDisplay;
}

function sourceHref(item = {}) {
  return item.sourceUrl || item.source_url || item.polymarketUrl || item.polymarket_url || item.marketUrl || item.eventUrl || item.event_url || item.url || '#';
}

const SOURCE_BRANDS = {
  polymarket: {
    label: 'Polymarket',
    logo: '/assets/logos/polymarket-icon-white.png',
    className: 'source-polymarket',
  },
  kalshi: {
    label: 'Kalshi',
    logo: '/assets/source-logos/kalshi-badge.svg',
    className: 'source-kalshi',
  },
};

function sourceKey(item = {}) {
  const raw = String(item.sourceKey || item.source || '').toLowerCase();
  if (raw.includes('kalshi')) return 'kalshi';
  return 'polymarket';
}

function sourceBrand(item = {}) {
  const key = sourceKey(item);
  return SOURCE_BRANDS[key] || SOURCE_BRANDS.polymarket;
}

function activityDisplay(item = {}) {
  if (sourceKey(item) !== 'kalshi') {
    return { value: money(volumeValue(item)), label: 'Volume', meta: `Vol ${money(volumeValue(item))}` };
  }
  const depth = number(item.liquidityRaw || item.bookDepthRaw || 0);
  const depthLabel = money(depth);
  return {
    value: depthLabel,
    label: 'Depth',
    meta: `Depth ${depthLabel}`,
  };
}

function category(item = {}) {
  return String(item.category || item.topic || item.family || 'Market').replace(/_/g, ' ');
}

function windowLabel(item = {}) {
  return String(item.window || item.dominantWindow || item.dominant_window || '').toUpperCase() || 'LIVE';
}

function title(item = {}) {
  const raw = String(
    item.cardHeadline ||
    item.headline ||
    item.question ||
    item.marketQuestion ||
    item.eventTitle ||
    item.sourceEventTitle ||
    'Prediction market repricing'
  ).replace(/\s+/g, ' ').trim();
  const cleaned = raw
    .replace(/\b([A-Z][A-Za-z.]*)\s+[xX]\s+([A-Z][A-Za-z.]*)\b/g, '$1-$2')
    .replace(/\s+over\s+(1h|6h|24h|7d|30d)$/i, '')
    .replace(/\s+over[,.!?]?$/i, '')
    .replace(/^Market participants\b/i, 'Traders')
    .replace(/^Market (confidence|probability|sentiment|support|pricing|odds|skepticism|bets)\b/i, '$1')
    .replace(/^Market (anticipation|expectations)\b/i, 'Expectations')
    .replace(/^Markets\b/i, 'Traders')
    .trim();
  return /^Will\b/i.test(cleaned) && !/[?.!]$/.test(cleaned) ? `${cleaned}?` : cleaned;
}

function tickerTitle(item = {}) {
  return String(item.tickerLabel || item.shortLabel || item.cardHeadline || item.headline || item.question || title(item))
    .replace(/\s+/g, ' ')
    .replace(/\b([A-Z][A-Za-z.]*)\s+[xX]\s+([A-Z][A-Za-z.]*)\b/g, '$1-$2')
    .replace(/^Will\s+/i, '')
    .trim();
}

function stripConsensusFiller(value = '') {
  return String(value || '')
    .replace(/\b([A-Z][A-Za-z.]*)\s+[xX]\s+([A-Z][A-Za-z.]*)\b/g, '$1-$2')
    .replace(/\s+(?:stays|remains)\s+(?:a\s+)?(?:long shot|unlikely|likely)$/i, '')
    .replace(/\s+is\s+strongly\s+favou?red(?:\s+to)?$/i, '')
    .replace(/^will\s+/i, '')
    .replace(/\?+$/, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function certainDisplayTitle(item = {}, compact = false) {
  const raw = compact
    ? (item.cardHeadline || item.headline || item.question || item.tickerLabel)
    : (item.cardHeadline || item.headline || item.question);
  const clean = stripConsensusFiller(raw);
  return clean;
}

function newMarketDisplayTitle(item = {}) {
  const clean = String(item.cardHeadline || item.headline || item.question || 'New prediction market')
    .replace(/\b([A-Z][A-Za-z.]*)\s+[xX]\s+([A-Z][A-Za-z.]*)\b/g, '$1-$2')
    .replace(/^new market\s*[:\-]?\s*/i, '')
    .replace(/^will\s+/i, '')
    .replace(/\?+$/, '')
    .replace(/\s+/g, ' ')
    .trim();
  return clean;
}

function storyTokens(item = {}) {
  const stop = new Set(['will', 'the', 'and', 'from', 'into', 'with', 'after', 'before', 'this', 'that', 'odds', 'market', 'markets', 'rise', 'rises', 'rose', 'jump', 'jumps', 'slide', 'slides', 'fall', 'falls', 'reprice', 'reprices', 'win', 'winning']);
  return title(item).toLowerCase()
    .replace(/[^a-z0-9$ ]+/g, ' ')
    .split(/\s+/)
    .filter((word) => word.length > 2 && !stop.has(word));
}

function isSameStory(a = {}, b = {}) {
  const hardA = a.slug || a.signalId || a.storyId || a.marketId || a.storyUrl || a.sourceUrl;
  const hardB = b.slug || b.signalId || b.storyId || b.marketId || b.storyUrl || b.sourceUrl;
  if (hardA && hardB && hardA === hardB) return true;

  const aTokens = storyTokens(a);
  const bTokens = storyTokens(b);
  if (!aTokens.length || !bTokens.length) return false;
  const aSet = new Set(aTokens);
  const bSet = new Set(bTokens);
  const shared = [...aSet].filter((word) => bSet.has(word)).length;
  return shared >= 3 && shared / Math.max(1, Math.min(aSet.size, bSet.size)) >= 0.64;
}

function uniqueStoryRows(items = [], limit = 3) {
  const out = [];
  for (const item of items.filter(Boolean)) {
    if (out.some((existing) => isSameStory(existing, item))) continue;
    out.push(item);
    if (out.length >= limit) break;
  }
  return out;
}

function normalize(raw = {}) {
  const windows = normalizeWindows(raw);
  const signals = unique([
    raw.lead,
    ...(raw.liveMoves || []),
    ...(raw.ticker || []),
    ...(raw.breaking || []),
    ...(raw.trending || []),
    ...(raw.signals || []),
    ...(raw.hot || []),
    ...(raw.items || []),
    ...(raw.sharp_moves || []),
    ...Object.values(windows).flat(),
  ].filter(Boolean));

  const payload = {
    generatedAt: raw.generatedAt || raw.generated_at || new Date().toISOString(),
    windows,
    assets: raw.assetOdds || raw.assetPredictions || [],
    ticker: raw.ticker || raw.liveMoves || [],
    certainNews: raw.certainNews || raw.certain_news || [],
    certainTicker: raw.certainTicker || raw.certain_ticker || raw.certainNews || raw.certain_news || [],
    newMarkets: raw.newMarkets || raw.new_markets || raw.firstReadings || raw.first_readings || raw.unpricedMarkets || raw.unpriced_markets || [],
    summary: raw.summary || {},
    signals,
  };
  // The backend is the only Top Story authority. A browser-side fallback can
  // bypass its volume, freshness, category, and quality gates.
  payload.lead = raw.lead || (payloadUsingFallback ? DEMO_CARDS['1h'][0] : null);
  return payload;
}

function leadScore(item = {}) {
  const windowWeight = { '1h': 4200, '6h': 3300, '24h': 2500 };
  const w = String(item.window || item.dominantWindow || item.dominant_window || '').toLowerCase();
  const volume = number(volumeValue(item));
  const probability = probabilityValue(item);
  return (windowWeight[w] || 0) + Math.abs(delta(item)) * 170 + Math.log10(Math.max(10, volume)) * 130 + probability * 2;
}

function pickTopStory(payload = {}) {
  const allowed = new Set(['1h', '6h', '24h']);
  const candidates = [
    ...rowsForWindow(payload, '1h'),
    ...rowsForWindow(payload, '6h'),
    ...rowsForWindow(payload, '24h'),
    ...(payload.signals || []),
  ].filter(Boolean)
    .filter((item) => allowed.has(String(item.window || item.dominantWindow || item.dominant_window || '').toLowerCase()))
    .sort((a, b) => leadScore(b) - leadScore(a));
  return candidates[0] || null;
}

function emergencyTopStory(payload = {}) {
  const isCrypto = (item = {}) => /crypto|bitcoin|ethereum|solana|token/i.test(`${category(item)} ${title(item)}`);
  // The backend remains authoritative. This only prevents an empty hero when a
  // valid edition is present but its explicit lead field is absent.
  for (const windowKey of ['24h', '6h', '1h']) {
    const row = rowsForWindow(payload, windowKey).find((item) => !isCrypto(item) && !isClosedOrPast(item));
    if (row) return row;
  }
  return null;
}

function sourceButton(item = {}, url = '#', className = '') {
  const brand = sourceBrand(item);
  const alt = brand.label === 'Kalshi' ? 'Kalshi' : '';
  return `<a class="poly-btn ${brand.className} ${className}" href="${safeHref(url)}" target="_blank" rel="noopener" aria-label="Open on ${brand.label}"><img src="${brand.logo}" alt="${alt}" /></a>`;
}

const PANEL_MARKS = Object.freeze({
  top: 'assets/logos/top-story-r14.png',
});

function panelMark(key = 'top') {
  const src = PANEL_MARKS[key] || PANEL_MARKS.top;
  return '<img class="panel-mark panel-mark-' + escapeHtml(key) + '" src="' + src + '" alt="" aria-hidden="true" />';
}

function leadContext(item = {}, previous = 0) {
  if (item.whyItMatters) return item.whyItMatters;
  if (item.marketContext) return item.marketContext;
  const vol = money(volumeValue(item));
  const d = Math.abs(delta(item));
  const cat = category(item).toLowerCase();
  if (cat.includes('asset') || cat.includes('crypto')) return `The contract is repricing a live asset-risk band, with ${vol} tracked behind the move.`;
  if (cat.includes('politic')) return `A political outcome moved ${Math.round(d)} points, enough to flag a fresh narrative or positioning shift.`;
  if (cat.includes('macro') || cat.includes('econom') || cat.includes('business')) return `The market is repricing a real-world outcome, with ${vol} visible in the move.`;
  return `The move from ${pct(previous)} to ${pct(probabilityValue(item))} is large enough to deserve attention beyond a raw price tick.`;
}

function renderLead(item) {
  if (!item) {
    $('#leadStory').innerHTML = `
      <div class="lead-kicker">${panelMark('top')}<b>Top Story</b></div>
      <div class="lead-empty">
        <strong>No 1h, 6h, or 24h move cleared the public threshold yet.</strong>
        <p>Top story is intentionally limited to fresh windows so the hero stays current.</p>
      </div>
    `;
    return;
  }

  const d = delta(item);
  const cls = d >= 0 ? 'up' : 'down';
  const previous = previousValue(item);
  const current = probabilityValue(item);
  const subtitleSeed = String(item.subtitle || item.storyLede || '').trim();
  const subtitleValues = [...subtitleSeed.matchAll(/(\d+(?:\.\d+)?)\s*%/g)].map((match) => number(match[1]));
  const titleValues = [...title(item).matchAll(/(\d+(?:\.\d+)?)\s*%/g)].map((match) => number(match[1]));
  const repeatsVisiblePair = [previous, current].every((value) => (
    subtitleValues.some((candidate) => Math.abs(candidate - value) <= 1) &&
    titleValues.some((candidate) => Math.abs(candidate - value) <= 1)
  ));
  // Preserve a useful support line even when the headline already includes
  // the price move. This lets the lead use its full width without repeating
  // the same probability pair below it.
  const subtitle = repeatsVisiblePair ? leadContext(item, previous) : (subtitleSeed || leadContext(item, previous));

  $('#leadStory').innerHTML = `
    <div class="lead-kicker">${panelMark('top')}<b>Top Story</b><em>${escapeHtml(windowLabel(item))} signal</em></div>
    <div class="lead-copy">
      <h1 class="lead-title">${escapeHtml(title(item))}</h1>
      ${subtitle ? `<p class="lead-subtitle">${escapeHtml(subtitle)}</p>` : ''}
    </div>
    <div class="lead-bottom">
      <div class="lead-metrics">
        <div class="lead-metric"><span class="lead-value primary">${pct(current)}</span><span class="lead-label">Current</span></div>
        <div class="lead-metric"><span class="lead-value ${cls}" aria-label="${d >= 0 ? 'Increase' : 'Decrease'} of ${Math.abs(Math.round(d))} points">${d >= 0 ? '+' : ''}${Math.round(d)}</span><span class="lead-label">Change · pts</span></div>
        <div class="lead-metric"><span class="lead-value">${pct(previous)}</span><span class="lead-label">Before</span></div>
        <div class="lead-metric"><span class="lead-value">${activityDisplay(item).value}</span><span class="lead-label">${activityDisplay(item).label}</span></div>
      </div>
      <a class="lead-action ${sourceBrand(item).className}" href="${safeHref(sourceHref(item))}" target="_blank" rel="noopener" aria-label="Open market on ${sourceBrand(item).label}"><span class="lead-poly"><img src="${sourceBrand(item).logo}" alt="${sourceBrand(item).label === 'Kalshi' ? 'Kalshi' : ''}" /></span><span><b>Open Market</b><small>View on ${sourceBrand(item).label}</small></span><i aria-hidden="true">↗</i></a>
    </div>
  `;
}

function showStatusBanner(message = '') {
  const banner = $('#statusBanner');
  if (!banner) return;
  if (!message) {
    banner.hidden = true;
    banner.textContent = '';
    return;
  }
  banner.textContent = message;
  banner.hidden = false;
}

function tickerRows(payload = {}) {
  const pool = unique([
    ...(payload.certainTicker || []),
    ...(payload.certainNews || []),
  ]).filter(Boolean);

  return pool
    .filter((item) => title(item) && !isClosedOrPast(item) && isFreshCertainItem(item))
    .filter((item) => {
      const current = probabilityValue(item);
      return current >= 80 && current < 99;
    })
    .sort((a, b) => number(volumeValue(b)) - number(volumeValue(a)) || Math.abs(probabilityValue(b) - 50) - Math.abs(probabilityValue(a) - 50))
    .slice(0, 15);
}

function renderTicker(payload) {
  const track = $('#tickerTrack');
  const rows = tickerRows(payload);
  const meta = $('#tickerMeta');
  if (meta) {
    meta.textContent = '';
    meta.hidden = true;
  }

  if (!rows.length) {
    track.classList.add('is-empty');
    track.innerHTML = '<span class="ticker-empty">No verified market tape items cleared the current threshold.</span>';
    return;
  }

  track.classList.remove('is-empty');
  const markup = rows.map((item) => {
    return `<a class="ticker-item" href="${safeHref(sourceHref(item))}" target="_blank" rel="noopener">
      <span class="ticker-source-dot" aria-hidden="true"></span>
      <b>${escapeHtml(certainDisplayTitle(item, true))}</b>
      <span class="ticker-probability">${pct(probabilityValue(item))}</span>
    </a><i class="ticker-sep"></i>`;
  }).join('');
  track.style.setProperty('--ticker-duration', `${Math.max(42, rows.length * 6.5)}s`);
  track.innerHTML = `<span class="ticker-sequence">${markup}</span>`;
  // Always duplicate the tape. Measuring immediately after injection is
  // timing-sensitive and could incorrectly freeze a valid tape as static.
  // Two identical sequences make the -50% loop deterministic at every width.
  track.classList.remove('is-static');
  track.insertAdjacentHTML('beforeend', `<span class="ticker-sequence" aria-hidden="true">${markup}</span>`);
}

function isClosedOrPast(item = {}) {
  const disabled = [item.closed, item.archived, item.resolved, item.settled];
  if (disabled.some((value) => value === true || value === 1 || ['true', '1', 'yes', 'closed', 'resolved', 'settled'].includes(String(value).toLowerCase()))) return true;
  const active = [item.active, item.acceptingOrders, item.accepting_orders, item.enableOrderBook, item.enable_order_book, item.isOpen, item.is_open];
  if (active.some((value) => value === false || value === 0 || ['false', '0', 'no'].includes(String(value).toLowerCase()))) return true;
  const text = `${item.status || ''} ${item.closed || ''} ${item.archived || ''} ${title(item)}`.toLowerCase();
  if (/\b(closed|resolved|archived|expired|past)\b/.test(text)) return true;
  const expiration = item.expiresAt || item.expires_at;
  const expiresAt = Date.parse(expiration || '');
  if (Number.isFinite(expiresAt) && expiresAt <= Date.now()) return true;
  const end = item.endDate || item.end_date || item.closeTime || item.close_time;
  if (!end) return false;
  const time = Date.parse(end);
  return Number.isFinite(time) && time < Date.now();
}

function certainRows(payload = {}) {
  // The ticker can carry more qualifying items than the initial three-card
  // panel. Combine both curated sources so the panel can rotate through the
  // complete current Certain News set.
  const explicit = unique([
    ...rawList(payload.certainNews),
    ...rawList(payload.certainTicker),
  ]);
  const derived = unique(explicit)
    .filter((item) => !isClosedOrPast(item))
    .filter((item) => isFreshCertainItem(item))
    .filter((item) => {
      // Certain News is the high-confidence side only. Resolved and near-100%
      // contracts remain excluded because they are outcomes, not forward intel.
      const current = probabilityValue(item);
      return current >= 80 && current < 99;
    })
    .sort((a, b) => {
      const aScore = number(volumeValue(a)) * 1.5 + probabilityValue(a) * 500 + Math.abs(delta(a)) * 2000;
      const bScore = number(volumeValue(b)) * 1.5 + probabilityValue(b) * 500 + Math.abs(delta(b)) * 2000;
      return bScore - aScore;
    });
  return uniqueStoryRows(derived, 12);
}

function itemTimestamp(item = {}) {
  const raw = item.observedAt || item.observed_at || item.updatedAt || item.updated_at || item.publishedAt || item.published_at || item.createdAt || item.created_at;
  const parsed = Date.parse(raw || '');
  return Number.isFinite(parsed) ? parsed : null;
}

function isFreshCertainItem(item = {}) {
  const timestamp = itemTimestamp(item);
  if (timestamp == null) return true;
  return Date.now() - timestamp <= 72 * 60 * 60 * 1000;
}

function intelContext(item = {}) {
  const parts = [windowLabel(item)];
  const vol = money(volumeValue(item));
  if (vol !== '$0') parts.push(`Vol ${vol}`);
  const d = delta(item);
  if (d) parts.push(`${d >= 0 ? '+' : ''}${Math.round(d)} pts`);
  return parts.join(' · ');
}

function panelScrollDuration(count) {
  // Keep every visible item on screen for the same cadence, even when the
  // two panels have different row counts.
  return `${Math.max(24, Math.round(count * 4.5))}s`;
}

function classifyCertainTitleLines(root) {
  const apply = () => {
    root.querySelectorAll('.intel-row:not([aria-hidden="true"]), .intel-scroll-sequence[aria-hidden="true"] .intel-row').forEach((row) => {
      const titleNode = row.querySelector('.intel-copy b');
      if (!titleNode) return;
      const range = document.createRange();
      range.selectNodeContents(titleNode);
      const lineTops = new Set(
        [...range.getClientRects()].map((rect) => Math.round(rect.top)),
      );
      row.dataset.titleLines = String(Math.max(1, Math.min(3, lineTops.size || 1)));
    });
  };
  requestAnimationFrame(apply);
  if (document.fonts?.ready) document.fonts.ready.then(apply).catch(() => {});
}

function renderCertain(payload = {}) {
  const rows = certainRows(payload);
  if (!rows.length) {
    $('#certainList').classList.remove('is-scrolling');
    $('#certainList').innerHTML = `
      <div class="intel-empty"><strong>No high-confidence future event yet.</strong><span>Shows liquid, unresolved markets priced from 80% to below 99%.</span></div>
    `;
    return;
  }
  const markup = rows.map((item) => {
    return `
    <a class="intel-row" href="${safeHref(sourceHref(item))}" target="_blank" rel="noopener">
      <span class="intel-copy"><b>${escapeHtml(certainDisplayTitle(item))}</b></span>
      <span class="intel-value"><b>${pct(probabilityValue(item))}</b></span>
    </a>`;
  }).join('');
  const clonedMarkup = markup.replaceAll('class="intel-row"', 'class="intel-row" tabindex="-1"');
  const duration = panelScrollDuration(rows.length);
  $('#certainList').classList.toggle('is-scrolling', rows.length > 1);
  $('#certainList').innerHTML = `
    <div class="intel-scroll-track" style="--intel-duration:${duration};--intel-step-count:${rows.length}">
      <div class="intel-scroll-sequence">${markup}</div>
      ${rows.length > 1 ? `<div class="intel-scroll-sequence" aria-hidden="true">${clonedMarkup}</div>` : ''}
    </div>
  `;
  $('#certainList').style.setProperty('--intel-duration', duration);
  classifyCertainTitleLines($('#certainList'));
}

function newMarketRows(payload = {}) {
  const explicit = [
    ...(payload.newMarkets || []),
    ...(payload.firstReadings || []),
    ...(payload.unpricedMarkets || []),
  ];
  // The backend curates this panel (sports/noise gates, real creation time,
  // remaining lifetime). Trust that curation; only derive from raw signals
  // when the payload carries no curated rows at all.
  const hasCuratedCollection = ['newMarkets', 'firstReadings', 'unpricedMarkets']
    .some((key) => Array.isArray(payload[key]));
  if (hasCuratedCollection) {
    return uniqueStoryRows(unique(explicit).filter((item) => !isClosedOrPast(item)), 5);
  }
  const derived = unique([...payload.signals, ...windowRows(payload)])
    .filter((item) => {
      const text = `${item.reasonCode || ''} ${item.triggerType || ''} ${item.signalType || ''} ${item.tags || ''} ${title(item)}`.toLowerCase();
      return /new|first|unpriced|fresh|launch|opened|listed/.test(text);
    })
    .sort((a, b) => {
      const topicScore = (item) => {
        const text = `${category(item)} ${title(item)}`.toLowerCase();
        if (/politic|election|government|tech|artificial intelligence|\bai\b|world|science/.test(text)) return 3;
        if (/crypto|bitcoin|ethereum|token|finance|price|stock|fed|rate/.test(text)) return 0;
        return 2;
      };
      return topicScore(b) - topicScore(a) || number(volumeValue(b)) - number(volumeValue(a)) || Math.abs(delta(b)) - Math.abs(delta(a));
    });
  return uniqueStoryRows(derived, 5);
}

function renderFooterStatus(payload = {}) {
  const target = $('#footerUpdatedAt');
  if (!target) return;
  const raw = payload.generatedAt || payload.generated_at;
  const updated = raw ? new Date(raw) : null;
  if (!updated || Number.isNaN(updated.getTime())) {
    target.textContent = '';
    return;
  }
  target.textContent = ` · Updated ${updated.toISOString().slice(11, 16)} UTC`;
}

function renderNewMarkets(payload = {}) {
  const rows = newMarketRows(payload);
  if (!rows.length) {
    $('#newMarketList').classList.remove('is-scrolling');
    $('#newMarketList').innerHTML = `
      <div class="intel-empty"><strong>No new/unpriced market cleared the filter yet.</strong><span>This slot fills only when a fresh market has enough signal to deserve attention.</span></div>
    `;
    return;
  }
  const markup = rows.map((item) => `
    <a class="intel-row" href="${safeHref(sourceHref(item))}" target="_blank" rel="noopener">
      <span class="intel-copy"><b>${escapeHtml(newMarketDisplayTitle(item))}</b></span>
    </a>
  `).join('');
  $('#newMarketList').classList.toggle('is-scrolling', rows.length > 1);
  $('#newMarketList').innerHTML = `<div class="intel-scroll-track">${markup}${rows.length > 1 ? markup.replaceAll('class="intel-row"', 'class="intel-row" aria-hidden="true" tabindex="-1"') : ''}</div>`;
  $('#newMarketList').style.setProperty('--intel-duration', `${Math.max(24, rows.length * 7)}s`);
}

function assetName(item = {}) {
  const raw = String(item.assetLabel || item.asset || item.shortLabel || item.symbol || '').trim();
  const text = `${raw} ${item.headline || ''} ${item.sourceContract || ''}`.toLowerCase();
  if (/\b(bitcoin|btc)\b/.test(text)) return 'Bitcoin';
  if (/\b(ethereum|eth)\b/.test(text)) return 'Ethereum';
  if (/\b(solana|sol)\b/.test(text)) return 'Solana';
  if (/\b(gold|xau)\b/.test(text)) return 'Gold';
  if (/\b(silver|xag)\b/.test(text)) return 'Silver';
  if (/\b(wti|crude|oil)\b/.test(text)) return 'WTI Oil';
  if (/\b(s&p|sp500|s p 500|spy)\b/.test(text)) return 'S&P 500';
  if (/\b(natural gas|natgas|henry hub)\b/.test(text)) return 'Natural Gas';
  return raw || 'Asset';
}

function assetTicker(name = '') {
  const map = { Bitcoin: 'BTC', Ethereum: 'ETH', Solana: 'SOL', Gold: 'XAU', Silver: 'XAG', 'WTI Oil': 'USOIL', 'S&P 500': 'SPX', 'Natural Gas': 'NG' };
  return map[name] || String(name).toUpperCase().slice(0, 5);
}

function assetIcon(name) {
  const key = String(name).toLowerCase();
  const normalizedKey = key.replace(/[^a-z0-9]+/g, '');
  const path = ICONS[key] || ICONS[normalizedKey];
  const needsContrast = new Set(['aapl', 'apple', 'amzn', 'amazon', 'nvda', 'nvidia']).has(normalizedKey);
  if (path) return `<img${needsContrast ? ' class="asset-logo-contrast"' : ''} src="${path}" alt="" />`;
  return `<span class="asset-glyph">${escapeHtml(assetTicker(name))}</span>`;
}

function parseRange(item = {}) {
  const raw = String(item.assetRange || item.thesisLabel || item.displayText || item.headline || '').replace(/^.*?:\s*/, '').trim();
  const rangeMatch = raw.match(/(\$?[0-9,.]+K?\s*[–-]\s*\$?[0-9,.]+K?)/i);
  const dateMatch = raw.match(/by\s+(.+)$/i);
  const range = rangeMatch ? rangeMatch[1] : raw.replace(/^Priced\s+/i, '').replace(/\s+by\s+.+$/i, '') || 'Price range';
  const date = dateMatch ? `by ${dateMatch[1]}` : 'by month-end';
  return {
    range: range.replace(/\s*[–]\s*/g, '-').replace(/\s*-\s*/g, '-'),
    date: date
      .replace(/by\s+July\s+31,\s+2026/i, 'by Jul 31')
      .replace(/by\s+July\s+2026/i, 'by Jul 31')
      .replace(/by\s+month-end/i, 'by month-end'),
  };
}

function assetPriority(a, b) {
  const order = { Bitcoin: 1, Ethereum: 2, Solana: 3, Gold: 4, 'WTI Oil': 5, Silver: 6, 'S&P 500': 7, 'Natural Gas': 8 };
  return (order[assetName(a)] || 99) - (order[assetName(b)] || 99) || Math.abs(delta(b)) - Math.abs(delta(a)) || number(volumeValue(b)) - number(volumeValue(a));
}

function conciseAssetOutlook(date = '') {
  return String(date)
    .replace(/^by\s+/i, '')
    .replace(/\bJanuary\b/gi, 'Jan')
    .replace(/\bFebruary\b/gi, 'Feb')
    .replace(/\bMarch\b/gi, 'Mar')
    .replace(/\bApril\b/gi, 'Apr')
    .replace(/\bJune\b/gi, 'Jun')
    .replace(/\bJuly\b/gi, 'Jul')
    .replace(/\bAugust\b/gi, 'Aug')
    .replace(/\bSeptember\b/gi, 'Sept')
    .replace(/\bOctober\b/gi, 'Oct')
    .replace(/\bNovember\b/gi, 'Nov')
    .replace(/\bDecember\b/gi, 'Dec')
    .replace(/\bmonth-end\b/gi, 'month end')
    .trim();
}

function assetOutlookLabel(items = []) {
  const horizons = [...new Set(items.map((item) => conciseAssetOutlook(parseRange(item).date)).filter(Boolean))];
  if (!horizons.length) return 'Outlook';
  return horizons.length === 1 ? horizons[0] : 'Mixed horizons';
}

function uniqueAssetRows(items = []) {
  const seen = new Set();
  const out = [];
  for (const item of items.filter(Boolean)) {
    const key = assetName(item).toLowerCase();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(item);
  }
  return out;
}

function renderAssets(items = []) {
  const real = uniqueAssetRows(items).sort(assetPriority);
  const source = real.length ? real : (payloadUsingFallback ? DEMO_ASSETS : []);
  const outlook = $('#assetOutlook');
  if (outlook) outlook.textContent = assetOutlookLabel(source.slice(0, 8));
  if (!source.length) {
    $('#assetList').innerHTML = '<div class="intel-empty asset-empty"><strong>No asset price range cleared yet.</strong><span>Shows BTC, ETH, SOL, gold, oil, silver, and index range moves when backed by market data.</span></div>';
    return;
  }

  const rows = source.slice(0, 8);
  const scrollingClass = rows.length > 1 ? ' is-scrolling' : '';
  const duration = panelScrollDuration(rows.length);
  const markup = rows.map((item) => {
    const name = assetName(item);
    const parsed = parseRange(item);
    // Direction is based on the shown range versus a verified current spot
    // price. Contract repricing is a separate signal and must not color
    // this arrow.
    const direction = String(item.rangeDirection || '').toLowerCase();
    const directionIcon = direction === 'up' ? '▲' : direction === 'down' ? '▼' : direction === 'flat' ? '•' : '';
    return `<a class="asset-row" href="${safeHref(sourceHref(item))}" target="_blank" rel="noopener" aria-label="${escapeHtml(`${name}: ${parsed.range}, ${parsed.date}`)}">
      <span class="asset-identity"><span class="asset-icon">${assetIcon(name)}</span><span class="asset-copy"><b>${escapeHtml(name)}</b><em>${escapeHtml(assetTicker(name))}</em></span></span>
      <span class="asset-range-wrap"><b class="asset-range">${escapeHtml(parsed.range)}${directionIcon ? ` <i class="asset-direction ${direction}">${directionIcon}</i>` : ''}</b></span>
    </a>`;
  }).join('');
  const clonedMarkup = markup.replaceAll('class="asset-row"', 'class="asset-row" tabindex="-1"');
  $('#assetList').innerHTML = `
    <div class="asset-body"><div class="asset-rows${scrollingClass}" style="--asset-duration:${duration}">
      <div class="asset-sequence">${markup}</div>
      ${rows.length > 1 ? `<div class="asset-sequence" aria-hidden="true">${clonedMarkup}</div>` : ''}
    </div></div>
  `;
}

function cardScore(item = {}) {
  const displayRank = number(item.displayRank, Number.NaN);
  if (Number.isFinite(displayRank)) return displayRank;
  const liquidity = number(item.liquidityRaw || item.liquidity);
  const relevantVolume = number(item.relevantVolume || item.volumeWindowRaw || item.volumeWindow || volumeValue(item));
  return liquidity * 1e9 + relevantVolume * 1e3 + Math.abs(delta(item));
}

function cardsForWindow(payload, windowKey) {
  // Window rails are an editorial surface owned by the backend. Rebuilding
  // them from the broad signals inventory can reintroduce the lead story,
  // bypass event diversification, and make the visible count inaccurate.
  const rows = unique(rowsForWindow(payload, windowKey))
    .filter((item) => {
      const current = probabilityValue(item);
      return current >= 0.5 && current < 99.5 && !isClosedOrPast(item);
    })
    .sort((a, b) => cardScore(b) - cardScore(a));
  const fallback = payloadUsingFallback ? (DEMO_CARDS[windowKey] || []) : [];
  return uniqueStoryRows([...rows, ...fallback], 8);
}

function windowTotal(payload, key) {
  return rowsForWindow(payload, key).length;
}

function renderEmptyCard(key, slot = 'reserved') {
  return `<article class="market-card empty-card reserved-card" data-category="waiting" aria-label="Reserved ${escapeHtml(key.toUpperCase())} market slot">
    <div class="card-top">
      <div>
        <div class="card-title">Awaiting the next qualified move</div>
        <div class="card-tags"><span>${escapeHtml(key.toUpperCase())}</span><span>•</span><span>${escapeHtml(slot)}</span></div>
      </div>
    </div>
    <div class="card-metrics"><span class="card-prob">--</span><span class="card-change">YES / NO</span></div>
    <div class="card-meta"><span>Vol --</span><span>Reserved for verified intel</span></div>
  </article>`;
}

function relativeStoryAge(value, fallback = '') {
  const timestamp = new Date(value || '');
  if (Number.isNaN(timestamp.getTime())) return fallback;
  const minutes = Math.max(0, Math.floor((Date.now() - timestamp.getTime()) / 60000));
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

function storyTimingLabel(item = {}) {
  const published = item.publishedAt || item.firstPublishedAt || '';
  const updated = item.updatedAt || item.freshness?.updatedAt || '';
  const fallback = item.ageLabel || item.lastUpdatedLabel || item.freshness?.label || '';
  const publishedTime = new Date(published || '').getTime();
  const updatedTime = new Date(updated || '').getTime();
  if (!Number.isFinite(publishedTime)) {
    return fallback && !/^live$/i.test(String(fallback).trim()) ? `Updated ${fallback}` : '';
  }
  const publishedLabel = `Published ${relativeStoryAge(published, fallback)}`;
  if (!Number.isFinite(updatedTime) || updatedTime - publishedTime < 60000) {
    return publishedLabel;
  }
  return `${publishedLabel} · Updated ${relativeStoryAge(updated, fallback)}`;
}

function renderCard(item = {}, { showWindow = false } = {}) {
  const d = delta(item);
  const cls = d >= 0 ? 'up' : 'down';
  const sourceUrl = sourceHref(item);
  const age = storyTimingLabel(item);
  return `<article class="market-card" data-category="${escapeHtml(category(item).toLowerCase())}">
    <div class="card-top">
      <div>
        ${showWindow ? `<span class="card-window-tag">${escapeHtml(windowLabel(item))}</span>` : ''}
        <div class="card-title">${escapeHtml(title(item))}</div>
      </div>
    </div>
    <div class="card-metrics">
      <span class="card-prob">${pct(probabilityValue(item))}</span>
      <span class="card-change ${cls}">${d >= 0 ? '▲' : '▼'} ${d >= 0 ? '+' : ''}${Math.round(d)} pts</span>
      ${sourceButton(item, sourceUrl, 'card-poly card-source-button')}
    </div>
    <div class="card-meta"><span>${escapeHtml(activityDisplay(item).meta)}</span></div>
    ${age ? `<span class="card-timing" title="Published and last-updated time">${escapeHtml(age)}</span>` : ''}
  </article>`;
}

function cardsForGroup(payload, group = {}) {
  const cards = unique((group.windows || []).flatMap((key) => cardsForWindow(payload, key)))
    .sort((a, b) => cardScore(b) - cardScore(a));
  return uniqueStoryRows(cards, 8);
}

function renderWindows(payload) {
  const primaryColumns = HOME_PRIMARY_WINDOW_GROUPS.map((group) => {
    const cards = cardsForGroup(payload, group);
    const primary = cards.slice(0, 2);
    const primaryMarkup = cards.length === 0
      ? renderEmptyCard(group.label, 'Primary')
      : primary.map((item) => renderCard(item, { showWindow: group.showWindow })).join('');
    const primaryCountClass = cards.length === 0 ? 1 : primary.length;
    return `<section class="window-column ${cards.length ? 'has-stories' : 'is-empty'}" data-window="${group.key}">
      <div class="window-head">
        <div class="window-label"><b>${escapeHtml(group.label)}</b><span>${escapeHtml(group.subtitle)}</span><em>${cards.length} moves</em></div>
        <a class="view-all" href="${group.route}"><span>view all</span></a>
      </div>
      <div class="card-list card-list-primary count-${primaryCountClass}">${primaryMarkup}</div>
      <a class="column-foot" href="${group.route}">explore the full ${escapeHtml(group.subtitle)} feed <span>→</span></a>
    </section>`;
  }).join('');

  const continuationSections = HOME_CONTINUATION_WINDOW_GROUPS.map((group) => {
    const continuation = cardsForGroup(payload, group).slice(2, 7);
    if (!continuation.length) return '';
    const continuationMarkup = continuation
      .map((item) => renderCard(item, { showWindow: group.showWindow }));
    return `<section class="window-continuation" data-window="${group.key}">
      <div class="window-head continuation-window-head">
        <div class="window-label"><b>${escapeHtml(group.label)}</b><span>${escapeHtml(group.subtitle)}</span><em>${continuation.length} additional moves</em></div>
        <a class="view-all" href="${group.route}"><span>view all</span></a>
      </div>
      <div class="card-list card-list-more count-${continuation.length}">${continuationMarkup.join('')}</div>
    </section>`;
  }).join('');

  $('#marketWindows').innerHTML = `<div class="primary-window-grid">${primaryColumns}</div>${continuationSections ? `<div class="continuation-stream">${continuationSections}</div>` : ''}`;
}

function surfaceIcon(key = '') {
  const paths = {
    top: '<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="2.2"/><path d="M12 4.5V2.8M19.5 12h1.7M12 19.5v1.7M4.5 12H2.8"/>',
  };
  return `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${paths[key] || paths.top}</svg>`;
}

function setupSearch(payload) {
  const input = $('#marketSearch');
  const results = $('#searchResults');
  if (!input || !results) return;
  const searchRows = unique([
    payload.lead,
    ...payload.signals,
    ...windowRows(payload),
    ...payload.assets.map((item) => ({ ...item, headline: `${assetName(item)} ${item.assetRange || item.headline || ''}` })),
    ...certainRows(payload),
    ...newMarketRows(payload),
  ].filter(Boolean)).slice(0, 220);

  input.addEventListener('input', () => {
    const q = input.value.trim().toLowerCase();
    if (!q) {
      results.hidden = true;
      return;
    }
    const rows = searchRows.filter((item) => `${title(item)} ${category(item)} ${assetName(item)}`.toLowerCase().includes(q)).slice(0, 8);
    results.innerHTML = rows.map((item) => `<a href="${safeHref(sourceHref(item))}" ${/^https?:/i.test(sourceHref(item)) ? 'target="_blank" rel="noopener"' : ''}><b>${escapeHtml(title(item))}</b><span>${pct(probabilityValue(item))}</span></a>`).join('') || '<a><b>No matching active market found</b><span>OddsQ</span></a>';
    results.hidden = false;
  });

  document.addEventListener('click', (event) => {
    if (!event.target.closest('.search-shell')) results.hidden = true;
  });
}

async function init() {
  const payload = normalize(await loadPayload());
  if (!payload.lead) payload.lead = emergencyTopStory(payload);
  showStatusBanner(payloadUsingFallback ? 'Showing cached demo shell - live feed unavailable' : '');
  renderFooterStatus(payload);
  renderLead(payload.lead);
  renderTicker(payload);
  renderCertain(payload);
  renderAssets(payload.assets);
  renderWindows(payload);
  setupSearch(payload);
}

init().catch((err) => {
  console.error(err);
  payloadUsingFallback = true;
  showStatusBanner('Showing cached demo shell - live feed unavailable');
  const fallback = normalize({});
  renderFooterStatus(fallback);
  renderLead(fallback.lead);
  renderTicker(fallback);
  renderCertain(fallback);
  renderAssets(DEMO_ASSETS);
  renderWindows(fallback);
  setupSearch(fallback);
});
