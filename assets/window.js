const $ = (selector) => document.querySelector(selector);

const WINDOW = document.body.dataset.window || '1h';
const WINDOW_TITLE = document.body.dataset.windowTitle || WINDOW.toUpperCase();
const WINDOW_SUBTITLE = document.body.dataset.windowSubtitle || 'Market Moves';

const WINDOW_NAV = [
  ['1h', '1 hour', 'intraday moves'],
  ['6h', '6 hours', 'intraday moves'],
  ['24h', '24 hours', 'daily moves'],
  ['7d', '7 days', 'weekly moves'],
  ['30d', '30 days', 'monthly moves'],
];

const WINDOW_GUIDE = {
  '1h': 'Fast repricing detected across the latest one-hour comparison window.',
  '6h': 'Session-level movement with a verified six-hour historical baseline.',
  '24h': 'Daily probability shifts that remain active and source-verifiable.',
  '7d': 'Developing weekly narratives that still clear the public evidence gate.',
  '30d': 'Longer-horizon repricing preserved through its active story lifecycle.',
};

const WINDOW_PAGE_TITLE = {
  '1h': '1 hour moves',
  '6h': '6 hour moves',
  '24h': '24 hour moves',
  '7d': '7 day moves',
  '30d': '30 day moves',
};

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
  if (/^(https?:\/\/|\/|#)/i.test(text)) return escapeHtml(text);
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
  const n = number(value);
  if (n >= 1_000_000_000) return `$${(n / 1_000_000_000).toFixed(1)}B`;
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `$${Math.round(n / 1_000)}K`;
  return n > 0 ? `$${Math.round(n)}` : '$0';
}

function rowsFromSection(section) {
  if (Array.isArray(section)) return section;
  if (Array.isArray(section?.items)) return section.items;
  if (Array.isArray(section?.rows)) return section.rows;
  if (Array.isArray(section?.markets)) return section.markets;
  return [];
}

function delta(item = {}) {
  if (item.deltaPoints != null) return number(item.deltaPoints);
  if (item.delta_points != null) return number(item.delta_points);
  if (item.delta != null) return number(item.delta);
  if (item.changePoints != null) return number(item.changePoints);
  if (item.change24h != null) return number(item.change24h);
  if (item.previousProbability != null && item.probability != null) return number(item.probability) - number(item.previousProbability);
  return 0;
}

function probabilityValue(item = {}) {
  return number(item.probability ?? item.currentProbability ?? item.current_probability ?? item.currentPrice ?? item.current_price ?? item.price);
}

function volumeValue(item = {}) {
  return item.volumeWindowRaw ?? item.volume_window_raw ?? item.volumeRaw ?? item.volume_raw ?? item.volume24h ?? item.volume ?? item.volumeLabel ?? item.volumeDisplay;
}

function sourceHref(item = {}) {
  return item.sourceUrl || item.source_url || item.polymarketUrl || item.polymarket_url || item.marketUrl || item.eventUrl || item.event_url || item.url || '#';
}

const SOURCE_BRANDS = {
  polymarket: { label: 'Polymarket', logo: '/assets/logos/polymarket-icon-white.png', className: 'source-polymarket' },
  kalshi: { label: 'Kalshi', logo: '/assets/source-logos/kalshi-badge.svg', className: 'source-kalshi' },
};

function sourceBrand(item = {}) {
  const raw = String(item.sourceKey || item.source || '').toLowerCase();
  return raw.includes('kalshi') ? SOURCE_BRANDS.kalshi : SOURCE_BRANDS.polymarket;
}

function activityDisplay(item = {}) {
  if (sourceBrand(item).label !== 'Kalshi') return `Vol ${money(volumeValue(item))}`;
  const depth = number(item.liquidityRaw || item.bookDepthRaw || 0);
  return `Depth ${money(depth)}`;
}

function storyHref(item = {}) {
  return sourceHref(item);
}

function category(item = {}) {
  return String(item.category || item.topic || item.family || 'Market').replace(/_/g, ' ');
}

function title(item = {}) {
  const raw = String(item.cardHeadline || item.headline || item.question || item.marketQuestion || 'Prediction market repricing')
    .replace(/\s+/g, ' ')
    .trim();
  const cleaned = raw
    .replace(/\s+over\s+(1h|6h|24h|7d|30d)$/i, '')
    .replace(/\s+over[,.!?]?$/i, '')
    .trim();
  return /^Will\b/i.test(cleaned) && !/[?.!]$/.test(cleaned) ? `${cleaned}?` : cleaned;
}

function sourceButton(item = {}, url = '#', className = '') {
  const brand = sourceBrand(item);
  const alt = brand.label === 'Kalshi' ? 'Kalshi' : '';
  return `<a class="poly-btn ${brand.className} ${className}" href="${safeHref(url)}" target="_blank" rel="noopener" aria-label="Open on ${brand.label}"><img src="${brand.logo}" alt="${alt}" /></a>`;
}

function cardScore(item = {}) {
  const liquidity = number(item.liquidityRaw || item.liquidity);
  const relevantVolume = number(item.relevantVolume || item.volumeWindowRaw || item.volumeWindow || volumeValue(item));
  return liquidity * 1e9 + relevantVolume * 1e3 + Math.abs(delta(item));
}

async function fetchJson(path, timeoutMs = 8000) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${path}?t=${Date.now()}`, {
      cache: 'no-store',
      signal: controller.signal,
    });
    if (!response.ok) return null;
    return response.json();
  } catch (_) {
    return null;
  } finally {
    clearTimeout(timeout);
  }
}

async function loadRows() {
  const editorial = await fetchJson('/out/current/frontend/v2/home.json') || await fetchJson('/out/frontend/v2/home.json');
  if (!editorial) throw new Error('window_feed_unavailable');
  const railRows = rowsFromSection(editorial?.windowSections?.[WINDOW] || editorial?.windows?.[WINDOW]);
  const lead = editorial?.lead;
  const leadWindow = String(lead?.window || lead?.dominantWindow || lead?.dominant_window || '').toLowerCase();
  // Homepage rails intentionally exclude the lead to avoid a duplicate card.
  // A dedicated timeframe page is the complete inventory, so restore that
  // backend-selected lead only when it belongs to this exact window.
  const editorialRows = lead && leadWindow === WINDOW ? [lead, ...railRows] : railRows;
  const seen = new Set();
  return editorialRows
    .filter((item) => {
      const key = item.surfaceDedupeKey || item.slug || item.signalId || item.marketId || item.storyUrl || item.sourceUrl || item.headline;
      if (!key || seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .sort((a, b) => cardScore(b) - cardScore(a));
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

function renderCard(item = {}) {
  const d = delta(item);
  const cls = d >= 0 ? 'up' : 'down';
  const age = storyTimingLabel(item);
  return `<article class="market-card" data-search="${escapeHtml(`${title(item)} ${category(item)}`.toLowerCase())}">
    <div class="card-top">
      <div>
        <div class="card-title">${escapeHtml(title(item))}</div>
        <div class="card-tags"><span>${escapeHtml(category(item).toLowerCase())}</span><span>•</span><span>${escapeHtml(WINDOW_TITLE)}</span></div>
      </div>
    </div>
    <div class="card-metrics">
      <span class="card-prob">${pct(probabilityValue(item))}</span>
      <span class="card-change ${cls}">${d >= 0 ? '▲' : '▼'} ${d >= 0 ? '+' : ''}${Math.round(d)} pts</span>
      ${sourceButton(item, sourceHref(item), 'card-poly card-source-button')}
    </div>
    <div class="card-meta"><span>${escapeHtml(activityDisplay(item))}</span></div>
    ${age ? `<span class="card-timing" title="Published and last-updated time">${escapeHtml(age)}</span>` : ''}
  </article>`;
}

function render(rows) {
  const grid = $('#windowGrid');
  const count = $('#windowCount');
  count.textContent = `${rows.length} verified move${rows.length === 1 ? '' : 's'}`;
  if (!rows.length) {
    grid.innerHTML = `<article class="market-card empty-card"><div class="card-title">No ${WINDOW_TITLE} move cleared the current public threshold.</div><div class="card-meta"><span>Awaiting qualified move</span></div></article>`;
    return;
  }

  grid.innerHTML = rows.map(renderCard).join('');
}

function renderLoading() {
  $('#windowCount').textContent = 'Loading verified moves';
  $('#windowGrid').innerHTML = Array.from({ length: 3 }, () => `
    <article class="market-card window-loading" aria-hidden="true">
      <span class="loading-line loading-line-wide"></span>
      <span class="loading-line"></span>
      <span class="loading-line loading-line-short"></span>
    </article>`).join('');
}

function renderUnavailable() {
  $('#windowCount').textContent = 'Feed unavailable';
  $('#windowGrid').innerHTML = `
    <article class="market-card empty-card window-unavailable">
      <div class="card-title">OddsQ could not load this window.</div>
      <div class="card-meta"><span>The existing public release is unchanged.</span></div>
      <button class="window-retry" type="button">Retry</button>
    </article>`;
  $('.window-retry')?.addEventListener('click', boot, { once: true });
}

function renderNotes() {
  const target = $('#windowNotes');
  if (!target) return;
  const navigation = WINDOW_NAV.map(([key, label, subtitle]) => {
    const href = key === WINDOW ? '#' : `/${key}`;
    return `<a href="${href}" class="${key === WINDOW ? 'active' : ''}" ${key === WINDOW ? 'aria-current="page"' : ''}><b>${label}</b><span>${escapeHtml(subtitle)}</span></a>`;
  }).join('');
  target.innerHTML = `
    <div class="window-guide-copy"><span>window guide</span><h2>${escapeHtml(WINDOW_TITLE)} · ${escapeHtml(WINDOW_SUBTITLE)}</h2><p>${escapeHtml(WINDOW_GUIDE[WINDOW] || WINDOW_GUIDE['24h'])} Cards remain source-linked and retire when their contract or story lifecycle expires.</p></div>
    <nav class="window-switcher" aria-label="Other market windows">${navigation}</nav>`;
}

async function boot() {
  $('#windowHeroTitle').textContent = WINDOW_PAGE_TITLE[WINDOW] || `${WINDOW_TITLE} ${WINDOW_SUBTITLE}`;
  const eyebrow = $('#windowHeroEyebrow');
  if (eyebrow) eyebrow.textContent = `${WINDOW_TITLE} · ${WINDOW_SUBTITLE}`;
  const heroDescription = document.querySelector('.window-page-hero p');
  if (heroDescription) heroDescription.textContent = `The complete, source-linked record of verified ${WINDOW_TITLE} market repricing.`;
  renderLoading();
  renderNotes();
  try {
    const rows = await loadRows();
    render(rows);
    const search = $('#marketSearch');
    if (search) {
      search.oninput = (event) => {
        const query = event.target.value.trim().toLowerCase();
        render(query ? rows.filter((item) => `${title(item)} ${category(item)}`.toLowerCase().includes(query)) : rows);
      };
    }
  } catch (err) {
    console.error(err);
    renderUnavailable();
  }
}

boot();
