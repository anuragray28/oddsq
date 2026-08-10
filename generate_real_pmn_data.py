import html, json, math, os, re, ssl, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUT = BASE / 'out'
OUT.mkdir(exist_ok=True)
STORIES = BASE / 'stories'
STORIES.mkdir(exist_ok=True)
CURATION_PATH = BASE / 'curation.json'
DEFAULT_CURATION = {
    'topic_limits': {'homepage_lead_pool_max_per_topic': 1, 'breaking_max_per_topic': 1, 'trending_max_per_topic': 1, 'browse_default_max_per_topic': 4},
    'source_freshness': {'fresh_hours': 24, 'soft_demote_after_hours': 72, 'hard_demote_after_hours': 336, 'never_lead_if_stale': True},
    'exclude_patterns': [],
    'quality_weights': {'absolute_move': 8, 'volume_24h': 18, 'liquidity': 8, 'source_freshness': 30, 'topic_repetition_penalty': 25, 'serious_news_bonus': 35, 'near_settled_penalty': 60},
}

def load_curation():
    try:
        loaded = json.loads(CURATION_PATH.read_text(encoding='utf-8'))
        merged = dict(DEFAULT_CURATION)
        for k, v in loaded.items():
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k] = {**merged[k], **v}
            else:
                merged[k] = v
        return merged
    except Exception as e:
        fetch_notes.append(f'curation.json unavailable, using defaults: {type(e).__name__}: {e}') if 'fetch_notes' in globals() else None
        return DEFAULT_CURATION

CURATION = load_curation()
EXCLUDE_RES = [re.compile(p, re.I) for p in CURATION.get('exclude_patterns', [])]

POLYMARKET_API = 'https://gamma-api.polymarket.com/markets?limit=250&active=true&closed=false&order=volume24hr&ascending=false'
KALSHI_BASES = [
    'https://api.elections.kalshi.com/trade-api/v2',
    'https://api.kalshi.com/trade-api/v2',
]
GALAXY_TOPIC_URL = 'https://www.galaxy.com/insights/topics/prediction-markets'
UA = 'Mozilla/5.0 PMN-live-newsroom/0.2 (+https://predictionmarketnews.com)'

fetch_notes = []


def f(x, d=0.0):
    try:
        if x in ('', None):
            return d
        return float(x)
    except Exception:
        return d


def fetch_json(url, timeout=30, verify=True):
    ctx = None if verify else ssl._create_unverified_context()
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json,text/plain,*/*'})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return json.load(r)


def fetch_text(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'ignore')


def fetch_polymarket():
    try:
        raw = fetch_json(POLYMARKET_API)
        fetch_notes.append(f'Polymarket Gamma: {len(raw)} markets fetched')
        return raw if isinstance(raw, list) else []
    except Exception as e:
        fetch_notes.append(f'Polymarket Gamma unavailable: {type(e).__name__}: {e}')
        return []


def fetch_kalshi():
    """Fetch usable Kalshi markets.

    The bulk /markets endpoint currently returns many multi-leg sports markets with
    null prices. For the page we first pull open events, keep non-gimmick/relevant
    categories, then hydrate each event; those hydrated market rows contain
    *_dollars price fields that can be normalized into PMN cards.
    """
    category_keep = re.compile(r'world|election|politic|econom|financial|fed|inflation|climate|weather|crypto|tech|science', re.I)
    title_skip = re.compile(r'\b(nba|nhl|mlb|ufc|tennis|soccer|football|parlay|multi.?game|runs scored|player|points|rebounds|assists)\b', re.I)
    for base in KALSHI_BASES:
        try:
            events_url = f'{base}/events?limit=200&status=open'
            data = fetch_json(events_url, timeout=20)
            events = data.get('events') if isinstance(data, dict) else []
            if not isinstance(events, list):
                continue
            chosen = []
            for ev in events:
                text = ' '.join(str(ev.get(k) or '') for k in ('title','category','series_ticker','event_ticker'))
                if title_skip.search(text):
                    continue
                if category_keep.search(text) or len(chosen) < 18:
                    chosen.append(ev)
                if len(chosen) >= 55:
                    break
            markets = []
            for ev in chosen:
                ticker = ev.get('event_ticker')
                if not ticker:
                    continue
                try:
                    detail = fetch_json(f'{base}/events/{urllib.parse.quote(str(ticker))}', timeout=12)
                    event_meta = detail.get('event') or ev
                    for m in detail.get('markets') or []:
                        merged = dict(m)
                        merged.setdefault('category', event_meta.get('category'))
                        merged.setdefault('event_title', event_meta.get('title'))
                        merged.setdefault('event_sub_title', event_meta.get('sub_title'))
                        markets.append(merged)
                except Exception as e:
                    fetch_notes.append(f'Kalshi event hydrate failed ({ticker}): {type(e).__name__}: {e}')
            if markets:
                fetch_notes.append(f'Kalshi: {len(markets)} hydrated markets from {len(chosen)} relevant events via {base}')
                return markets
            fetch_notes.append(f'Kalshi: events reachable at {base}, but no hydrated relevant markets returned')
        except Exception as e:
            fetch_notes.append(f'Kalshi endpoint failed ({base}): {type(e).__name__}: {e}')
    return []


def html_clean(s):
    s = re.sub(r'<script.*?</script>', ' ', s, flags=re.S | re.I)
    s = re.sub(r'<style.*?</style>', ' ', s, flags=re.S | re.I)
    s = re.sub(r'<[^>]+>', ' ', s)
    s = re.sub(r'&nbsp;|&#160;', ' ', s)
    s = s.replace('&amp;', '&').replace('&quot;', '"').replace('&#x27;', "'")
    return re.sub(r'\s+', ' ', s).strip()


def fetch_galaxy_research(limit=8):
    try:
        text = fetch_text(GALAXY_TOPIC_URL, timeout=20)
        slugs = []
        for m in re.finditer(r'href="(/insights/research/[^"]+)"', text):
            slug = m.group(1)
            if slug not in slugs:
                slugs.append(slug)
        notes = []
        for slug in slugs[:limit * 2]:
            idx = text.find(f'href="{slug}"')
            chunk = text[max(0, idx - 900): idx + 1800]
            clean = html_clean(chunk)
            # Pull a readable title from the card context. Galaxy cards usually contain
            # "Research • date Title tags..."; fall back to slug title if parsing fails.
            title = None
            m = re.search(r'Research\s+•\s+[^A-Z]*(?:[A-Z][a-z]+\s+\d{1,2},\s+\d{4})\s+(.+?)(?:\s+(?:Bitcoin|Cryptocurrency|DeFi|Markets & Macro|Prediction Markets|Regulation|Solana|Stablecoins|Weekly Top Stories|Research)\b)', clean)
            if m:
                title = m.group(1).strip()
            if not title:
                parts = slug.rstrip('/').split('/')[-1].split('-')
                title = ' '.join(w.upper() if w in ('ai', 'defi') else w.capitalize() for w in parts)
            if not title or title in {n.get('title') for n in notes}:
                continue
            notes.append({
                'source': 'Galaxy Research',
                'sourceLogo': 'G',
                'type': 'research',
                'category': 'RESEARCH',
                'title': title[:150],
                'headline': title[:150],
                'url': urllib.parse.urljoin('https://www.galaxy.com', slug),
                'topicKey': 'galaxy-research',
            })
            if len(notes) >= limit:
                break
        fetch_notes.append(f'Galaxy Research: {len(notes)} prediction-market notes fetched')
        return notes
    except Exception as e:
        fetch_notes.append(f'Galaxy Research unavailable: {type(e).__name__}: {e}')
        return []


def fmt_money(v):
    v = f(v)
    if v >= 1_000_000_000:
        return f'${v/1_000_000_000:.1f}B'
    if v >= 1_000_000:
        return f'${v/1_000_000:.1f}M'
    if v >= 1_000:
        return f'${v/1_000:.0f}K'
    return f'${v:.0f}'


def clean_question(q):
    q = re.sub(r'\s+', ' ', (q or '').strip())
    return q[:170]


def editorial_q(q):
    q = clean_question(q)
    q = q.replace('(HIGH)', '').replace('(LOW)', '')
    q = q.replace('WTI Crude Oil (WTI)', 'WTI crude')
    q = q.replace('US x Iran', 'US-Iran')
    q = re.sub(r'Will the Iran ceasefire continue through', 'Will the Iran ceasefire hold through', q, flags=re.I)
    q = re.sub(r'the Iran ceasefire continue through', 'the Iran ceasefire holding through', q, flags=re.I)
    q = q.replace('Open AI', 'OpenAI')
    q = re.sub(r'\s+', ' ', q).strip()
    q = q.replace(' ?', '?')
    return q


def get_category_text(q, fallback='WORLD'):
    q = (q or '').lower()
    if any(w in q for w in ['bitcoin','ethereum','crypto','solana','xrp','btc','eth','coinbase','microstrategy']): return 'CRYPTO'
    if any(w in q for w in ['trump','biden','election','senate','president','minister','congress','mayor','governor']): return 'POLITICS'
    if any(w in q for w in ['fed','rate','inflation','recession','stock','nasdaq','s&p','oil','wti','gdp','cpi']): return 'MACRO'
    if any(w in q for w in ['nba','nhl','championship','ufc','game','match','league','world cup','baseball','soccer','football']): return 'SPORTS'
    if any(w in q for w in ['openai','ai','google','tesla','apple','nvidia','spacex']): return 'TECH'
    if any(w in q for w in ['iran','israel','russia','china','war','peace','airspace','hormuz','ceasefire']): return 'WORLD'
    return fallback


def get_poly_category(m):
    evs = m.get('events') or []
    if evs and isinstance(evs, list):
        e = evs[0]
        for k in ('category','title'):
            v = e.get(k)
            if v and len(str(v)) < 26:
                return str(v).upper()
    return get_category_text(m.get('question'), 'WORLD')


def topic_key(q):
    ql = (q or '').lower()
    # Broad newsroom clusters: front page should not be flooded by date/threshold variants.
    if any(w in ql for w in ['wti', 'crude', 'oil']): return 'oil'
    if any(w in ql for w in ['iran', 'hormuz', 'us-iran', 'u.s. invade', 'enriched uranium', 'ceasefire', 'airspace']): return 'iran'
    if any(w in ql for w in ['fed', 'rate cut', 'inflation', 'cpi']): return 'fed'
    if any(w in ql for w in ['bitcoin', 'btc', 'microstrategy']): return 'bitcoin'
    if any(w in ql for w in ['openai', 'anthropic']): return 'openai'
    if 'kalshi' in ql: return 'kalshi'
    words = re.findall(r'[a-z0-9]+', ql)
    return '-'.join(words[:4]) if words else 'misc'


def previous_prob(prob, ch24):
    return max(0, min(100, round(prob - ch24)))


def signal_type(prob, ch24):
    if abs(ch24) >= 20: return 'MARKET SHOCK'
    if abs(ch24) >= 8: return 'SHARP MOVE'
    if prob >= 80: return 'HIGH ODDS'
    if prob <= 10: return 'TAIL RISK'
    if abs(ch24) >= 3: return 'REPRICING'
    return 'MARKET WATCH'


def direction_phrase(ch24):
    if ch24 >= 15: return 'surges'
    if ch24 >= 8: return 'climbs'
    if ch24 >= 3: return 'edges higher'
    if ch24 <= -15: return 'tumbles'
    if ch24 <= -8: return 'falls'
    if ch24 <= -3: return 'edges lower'
    return 'holds'


def readable_outcome(q):
    text = q.strip().rstrip('?')
    text = re.sub(r'^Will\s+', '', text, flags=re.I)
    text = re.sub(r'\s+by\s+', ' by ', text, flags=re.I)
    replacements = [
        (r'^the Iran ceasefire continue through', 'the Iran ceasefire holding through'),
        (r'^the Iran ceasefire hold through', 'the Iran ceasefire holding through'),
        (r'^Iran ceasefire continue through', 'the Iran ceasefire holding through'),
        (r'^Iran ceasefire hold through', 'the Iran ceasefire holding through'),
        (r'^the U\.S\. invade', 'a U.S. invasion of'),
        (r'^U\.S\. invade', 'a U.S. invasion of'),
        (r'^([A-Z][A-Za-z .-]+) win the ', r'\1 winning the '),
        (r'^Open AI', 'OpenAI'),
        (r'Open AI', 'OpenAI'),
        (r'^Iran closes its airspace', 'Iran closing its airspace'),
        (r'^Strait of Hormuz traffic returns', 'Strait of Hormuz traffic returning'),
        (r'^US-Iran permanent peace deal', 'a US-Iran permanent peace deal'),
        (r'^US-Iran diplomatic meeting', 'a US-Iran diplomatic meeting'),
        (r'^MicroStrategy sells', 'MicroStrategy selling'),
        (r'^Bitcoin reach', 'Bitcoin reaching'),
        (r'^Ethereum reach', 'Ethereum reaching'),
        (r'^Before 2030:\s*', ''),
        (r'^Before Jan 1, 2027:\s*', ''),
        (r'^Government wins:\s*', 'the government winning a case where '),
        (r'^US obtains', 'the U.S. obtaining'),
    ]
    for pat, repl in replacements:
        text = re.sub(pat, repl, text, flags=re.I)
    text = re.sub(r'^Will\s+', '', text, flags=re.I)
    text = re.sub(r'where\s+Will\s+', 'where ', text, flags=re.I)
    text = re.sub(r'where\s+a court find\b', 'where a court finds', text, flags=re.I)
    text = re.sub(r'^Oil:\s*What will be ', 'oil as ', text, flags=re.I)
    text = re.sub(r'^(Blue Origin|SpaceX) land\b', r'\1 landing', text, flags=re.I)
    text = re.sub(r'^(the U\.S\. State Department) issue\b', r'\1 issuing', text, flags=re.I)
    text = text.replace('Us-Iran', 'US-Iran').replace('uS-Iran', 'US-Iran')
    text = text.replace('microStrategy', 'MicroStrategy')
    return text or q


def commodity_headline(q, prob, ch24):
    prev = previous_prob(prob, ch24)
    ql = q.lower()
    target = re.search(r'(?:hit|reach|touch|above)\s+(\$[0-9,]+)', q, re.I)
    level = target.group(1) if target else 'the target'
    month = re.search(r'\b(in|by)\s+([A-Z][a-z]+(?:\s+\d{1,2})?)', q)
    when = f" {month.group(1)} {month.group(2)}" if month else ''
    commodity = 'WTI crude' if any(w in ql for w in ['wti', 'crude', 'oil']) else 'the commodity'
    if abs(ch24) >= 8:
        if ch24 < 0:
            return f'{commodity} {level} touch risk falls to {prob}%{when} after a {abs(ch24):.0f}-point repricing'
        return f'{commodity} {level} touch risk climbs to {prob}%{when}, up from {prev}% yesterday'
    return f'Markets price a {prob}% chance {commodity} touches {level}{when}'


def geopolitics_headline(q, prob, ch24):
    outcome = readable_outcome(q)
    prev = previous_prob(prob, ch24)
    if abs(ch24) >= 8:
        if ch24 > 0:
            return f'Traders raise the chance of {outcome} to {prob}%, up from {prev}% in 24h'
        return f'Traders cut the chance of {outcome} to {prob}%, down from {prev}% in 24h'
    if prob <= 10:
        return f'Market keeps {outcome} as a {prob}% tail risk'
    return f'Markets now price {outcome} at {prob}%'


def crypto_headline(q, prob, ch24):
    outcome = readable_outcome(q)
    prev = previous_prob(prob, ch24)
    if 'MicroStrategy selling' in outcome:
        if abs(ch24) >= 8:
            direction = 'drops' if ch24 < 0 else 'rises'
            return f'MicroStrategy Bitcoin-sale risk {direction} to {prob}%, versus {prev}% yesterday'
        return f'Markets price MicroStrategy Bitcoin-sale risk at {prob}%'
    if abs(ch24) >= 8:
        if ch24 > 0:
            return f'Crypto traders lift the chance of {outcome} to {prob}%, up from {prev}%'
        return f'Crypto traders mark the chance of {outcome} down to {prob}%, from {prev}%'
    return f'Crypto traders price {outcome} at {prob}%'


def macro_headline(q, prob, ch24):
    outcome = readable_outcome(q)
    prev = previous_prob(prob, ch24)
    cut = re.search(r'(?:cut|lower).{0,24}?([0-9]{1,3})\s*(?:bps|basis points)', q, re.I)
    hike = re.search(r'(?:increase|raise|hike).{0,24}?([0-9]{1,3})\s*(?:bps|basis points)', q, re.I)
    if cut:
        event = f'a {cut.group(1)} bps Fed rate cut'
    elif hike:
        event = f'a {hike.group(1)} bps Fed rate hike'
    elif re.search(r'\brate cut\b|cut rates|lower rates', q, re.I):
        event = 'a Fed rate cut'
    elif re.search(r'\binflation|cpi\b', q, re.I):
        event = outcome
    else:
        event = outcome
    if abs(ch24) >= 8:
        verb = 'lift' if ch24 > 0 else 'cut'
        direction = f', versus {prev}% yesterday'
        return f'Macro traders {verb} {event} odds to {prob}%{direction}'
    return f'Traders price a {prob}% chance of {event}'


def default_headline(q, prob, ch24):
    outcome = readable_outcome(q)
    prev = previous_prob(prob, ch24)
    ql = q.lower()
    if 'openai' in ql and 'anthropic' in ql and 'ipo' in ql:
        leader = 'OpenAI' if re.search(r'openai', outcome, re.I) else 'AI'
        if abs(ch24) >= 8:
            return f'{leader} IPO-first odds move to {prob}% as traders reprice the AI race'
        return f'Traders price the AI IPO race at {prob}% for {leader}'
    if 'prime minister of united kingdom' in ql:
        name = re.sub(r'\s+be the next Prime Minister of United Kingdom.*', '', outcome, flags=re.I).strip()
        return f'UK leadership market prices {name} at {prob}%'
    if 'first trillionaire' in ql:
        person = re.sub(r'\s+be the world.*', '', outcome, flags=re.I).strip()
        return f'Trillionaire-watch market prices {person} at {prob}%'
    if prob >= 98:
        return f'Market nearly settles around {outcome}'
    if prob <= 2:
        return f'Traders almost rule out {outcome}'
    if abs(ch24) >= 8:
        direction = 'up' if ch24 > 0 else 'down'
        return f'Traders mark {outcome} {direction} to {prob}%, from {prev}%'
    if prob >= 80:
        return f'Traders put {outcome} near consensus at {prob}%'
    if prob <= 10:
        return f'{outcome} sits as a {prob}% tail risk'
    return f'Traders price {outcome} at {prob}%'


def headline(q, prob, ch24):
    q = editorial_q(q)
    ql = q.lower()
    if any(w in ql for w in ['wti', 'crude', 'oil', 'gas', 'gold', 'silver']) and re.search(r'\$[0-9,]+', q):
        return commodity_headline(q, prob, ch24)
    if any(w in ql for w in ['iran', 'israel', 'war', 'peace', 'airspace', 'hormuz', 'diplomatic', 'ceasefire']):
        return geopolitics_headline(q, prob, ch24)
    if any(w in ql for w in ['bitcoin', 'btc', 'ethereum', 'eth', 'microstrategy', 'solana', 'xrp']):
        return crypto_headline(q, prob, ch24)
    if any(w in ql for w in ['fed', 'rate', 'inflation', 'cpi', 'recession', 'gdp']):
        return macro_headline(q, prob, ch24)
    return default_headline(q, prob, ch24)


def fake_series(prob, ch24, ch7=0):
    start = max(1, min(99, prob - (ch7 or ch24 or 0)))
    vals = []
    for i in range(13):
        t = i / 12
        base = start * (1 - t) + prob * t
        wiggle = math.sin(i * 1.7) * min(3, max(1, abs(ch24) / 4))
        vals.append(round(max(1, min(99, base + wiggle))))
    vals[-1] = prob
    return vals


def score_base(prob, ch24, vol24, liq):
    return math.log10(max(vol24,1))*18 + abs(ch24)*4 + math.log10(max(liq,1))*8 + (14 if prob>=80 or prob<=10 else 0)


def source_age_hours(stamp):
    if not stamp:
        return None
    raw = str(stamp).strip()
    try:
        if raw.endswith('Z'):
            raw = raw[:-1] + '+00:00'
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() / 3600)
    except Exception:
        return None


def freshness_penalty(stamp):
    cfg = CURATION.get('source_freshness', {})
    fresh = f(cfg.get('fresh_hours'), 24)
    soft = f(cfg.get('soft_demote_after_hours'), 72)
    hard = f(cfg.get('hard_demote_after_hours'), 336)
    age = source_age_hours(stamp)
    if age is None:
        return 8
    if age > hard:
        return 90
    if age > soft:
        return 45
    if age > fresh:
        return 18
    return 0


def low_quality_question(text):
    raw = str(text or '')
    if any(rx.search(raw) for rx in EXCLUDE_RES):
        return True
    return re.search(r'kiss|will elon musk|elon tweet|trump.*(kiss|praise|elon)|praise.*elon|hantavirus|pandemic|up or down|winner|above \$[0-9,]+ on|\bvs\.?\b|game [0-9]|o/u|set [0-9]|lol|fc win|quadra|total [0-9]|spread|moneyline', raw, re.I)

FUTURE_TECH_RE = re.compile(r'openai|anthropic|nvidia|\bai\b|artificial intelligence|chips?|semiconductor|spacex|tesla|robot|biotech|energy|fusion|ipo|startup', re.I)
REAL_WORLD_RE = re.compile(r'iran|israel|russia|china|war|peace|ceasefire|airspace|hormuz|election|president|minister|congress|senate|court|regulation|fed|inflation|oil|wti|recession|bitcoin|ethereum', re.I)
MAINSTREAM_RE = re.compile(r'trump|openai|anthropic|nvidia|bitcoin|ethereum|iran|israel|oil|fed|spacex|tesla|world cup', re.I)
WEIRD_RE = re.compile(r'weird|kiss|elon.*mars|hantavirus|pandemic|celebrity|survivor|song|album|movie|ufc|nba|nhl|mlb|world cup|sports|game [0-9]|winner', re.I)
UNCLEAR_RE = re.compile(r'\bthis\b|\bthat\b|unclear|other|any of|which .* first|above \$[0-9,]+ on', re.I)


def clamp01(x):
    return max(0.0, min(1.0, float(x)))


def category_from_item_text(item):
    return ' '.join(str(item.get(k) or '') for k in ('category','topicKey','question','headline','source'))


def future_relevance_score(text):
    if FUTURE_TECH_RE.search(text):
        return 1.0
    if re.search(r'bitcoin|ethereum|crypto|fed|oil|energy|election|regulation', text, re.I):
        return 0.7
    if re.search(r'culture|sports|entertainment', text, re.I):
        return 0.25
    return 0.45


def real_world_importance_score(text):
    if re.search(r'war|peace|ceasefire|iran|israel|airspace|hormuz|fed|inflation|oil|election|president|minister|court|regulation', text, re.I):
        return 1.0
    if re.search(r'openai|anthropic|nvidia|bitcoin|ethereum|spacex|tesla|ipo', text, re.I):
        return 0.75
    if WEIRD_RE.search(text):
        return 0.2
    return 0.45


def wording_clarity_score(headline_text, question_text):
    h = str(headline_text or '')
    q = str(question_text or '')
    score = 1.0
    if h.lower().startswith('probability check') or h.lower().startswith('will '): score -= 0.45
    if re.search(r'\bwill .* market (lifts|cuts|jumps|drops)\b', h, re.I): score -= 0.25
    if len(h) > 132: score -= 0.20
    if re.search(r'\b(be|win|visit|hold) the\b.*\bby\b.*\bby\b', h, re.I): score -= 0.15
    if UNCLEAR_RE.search(q): score -= 0.15
    return clamp01(score)


def novelty_score(item, topic_seen=None):
    topic_seen = topic_seen or {}
    key = item.get('topicKey') or topic_key(item.get('question',''))
    seen = topic_seen.get(key, 0)
    return 1.0 if seen == 0 else 0.45 if seen == 1 else 0.1


def editorial_score(item, topic_seen=None):
    """Editorial ranking, not just market movement.

    Product question: what are markets pricing about the real world/future that matters now?
    Stored on every item so frontend sorting can prefer editorial value over raw volatility.
    """
    text = category_from_item_text(item)
    prob = f(item.get('probability'))
    ch24 = abs(f(item.get('change24h')))
    vol = parse_money_text(item.get('volume24h') or item.get('volume'))
    liq = parse_money_text(item.get('liquidity'))
    age = item.get('sourceFreshnessHours')
    try:
        age = float(age) if age is not None else None
    except Exception:
        age = None
    future = future_relevance_score(text)
    real = real_world_importance_score(text)
    movement = clamp01(ch24 / 30)
    volume_score = clamp01(math.log10(max(vol, 1)) / 7)
    liquidity_score = clamp01(math.log10(max(liq, 1)) / 7)
    volume_liquidity = clamp01((volume_score + liquidity_score) / 2)
    freshness = 1.0 if age is not None and age <= 24 else 0.55 if age is not None and age <= 72 else 0.15
    clarity = wording_clarity_score(item.get('headline'), item.get('question'))
    novelty = novelty_score(item, topic_seen)
    weights = CURATION.get('quality_weights', {})
    w_move = f(weights.get('absolute_move'), 8)
    w_volume = f(weights.get('volume_24h'), 18)
    w_liquidity = f(weights.get('liquidity'), 8)
    w_fresh = f(weights.get('source_freshness'), 30)
    w_repeat = f(weights.get('topic_repetition_penalty'), 25)
    w_serious = f(weights.get('serious_news_bonus'), 35)
    w_settled = f(weights.get('near_settled_penalty'), 60)
    base = 100 * (future * .28 + real * .28 + clarity * .22 + novelty * .12 + volume_liquidity * .10)
    score = base
    score += movement * w_move
    score += volume_score * w_volume
    score += liquidity_score * w_liquidity
    score += freshness * w_fresh
    if real >= 0.75 and not WEIRD_RE.search(text):
        score += w_serious

    penalties = []
    if item.get('sourceIsStale') or (age is not None and age > 72):
        score -= w_fresh * 1.5; penalties.append('stale_source')
    if prob >= 97 or prob <= 3:
        score -= w_settled; penalties.append('near_settled')
    if vol < 5_000 and liq < 10_000:
        score -= 18; penalties.append('thin_liquidity')
    if WEIRD_RE.search(text):
        score -= 30; penalties.append('sports_weird_or_low_news')
    if UNCLEAR_RE.search(str(item.get('question') or '')):
        score -= 12; penalties.append('unclear_question')
    if novelty < 0.5:
        score -= w_repeat * (1 - novelty); penalties.append('duplicate_topic_cluster')
    item['editorialScore'] = round(score, 3)
    item['editorialSignals'] = {
        'futureRelevance': round(future, 2), 'realWorldImportance': round(real, 2),
        'marketMovement': round(movement, 2), 'volumeLiquidity': round(volume_liquidity, 2),
        'freshness': round(freshness, 2), 'wordingClarity': round(clarity, 2),
        'novelty': round(novelty, 2), 'penalties': penalties,
    }
    item['score'] = item['editorialScore']
    return item['editorialScore']


def parse_money_text(text):
    m = re.search(r'([0-9.]+)\s*([KMB])?', str(text or '').replace('$','').replace(',',''), re.I)
    if not m:
        return 0.0
    mult = {'K':1e3,'M':1e6,'B':1e9}.get((m.group(2) or '').upper(), 1)
    return f(m.group(1)) * mult


def parse_prices(m):
    try:
        vals = json.loads(m.get('outcomePrices') or '[]')
        return [f(v) for v in vals]
    except Exception:
        return []


def source_url_poly(m):
    slug = m.get('slug') or ''
    return f'https://polymarket.com/market/{slug}' if slug else 'https://polymarket.com/'


def poly_item(m):
    prices = parse_prices(m)
    p = prices[0] if prices else f(m.get('lastTradePrice'))
    prob = max(0, min(100, round(p*100)))
    ch24 = round(f(m.get('oneDayPriceChange'))*100, 1)
    ch1h = round(f(m.get('oneHourPriceChange'))*100, 1)
    ch7 = round(f(m.get('oneWeekPriceChange'))*100, 1)
    q = editorial_q(m.get('question'))
    vol24 = f(m.get('volume24hr') or m.get('volume24hrClob'))
    liq = f(m.get('liquidityNum') or m.get('liquidity'))
    updated = m.get('updatedAt')
    stale_penalty = freshness_penalty(updated)
    return {
        'source':'Polymarket', 'sourceLogo':'◆', 'category':get_poly_category(m),
        'signalType': signal_type(prob, ch24), 'topicKey': topic_key(q),
        'previousProbability24h': previous_prob(prob, ch24), 'question':q,
        'headline': headline(q, prob, ch24), 'probability':prob, 'change24h':ch24,
        'change1h':ch1h, 'change7d':ch7, 'volume24h':fmt_money(vol24),
        'volume':fmt_money(m.get('volumeNum') or m.get('volume')), 'liquidity':fmt_money(liq),
        'url':source_url_poly(m), 'slug':'poly-' + str(m.get('slug') or m.get('conditionId') or q),
        'marketScore': score_base(prob, ch24, vol24, liq) - stale_penalty, 'score': score_base(prob, ch24, vol24, liq) - stale_penalty,
        'series': fake_series(prob, ch24, ch7), 'seriesIsReal': False, 'seriesSource':'synthetic_trend_from_24h_7d_changes',
        'updatedAt':updated, 'sourceFreshnessHours': source_age_hours(updated), 'sourceIsStale': stale_penalty >= 45
    }


def cents_to_prob(*vals):
    nums = [f(v, None) for v in vals if v not in (None, '')]
    nums = [x for x in nums if x is not None and x >= 0]
    if not nums:
        return 0
    n = nums[0] if len(nums) == 1 else sum(nums[:2]) / min(2, len(nums))
    if n <= 1:
        return round(n * 100)
    return round(n)


def kalshi_url(m):
    ticker = (m.get('ticker') or m.get('market_ticker') or '').lower()
    event = (m.get('event_ticker') or '').lower()
    if event and ticker:
        return f'https://kalshi.com/markets/{event}/{ticker}'
    if ticker:
        return f'https://kalshi.com/markets/{ticker}'
    return 'https://kalshi.com/markets'


def kalshi_item(m):
    base_q = m.get('title') or m.get('event_title') or m.get('subtitle') or m.get('ticker') or 'Kalshi market'
    outcome = m.get('yes_sub_title')
    if outcome and outcome.lower() not in str(base_q).lower()[:24]:
        base_q = f"{outcome}: {base_q}"
    q = editorial_q(base_q)
    prob = cents_to_prob(
        m.get('last_price_dollars'), m.get('yes_bid_dollars'), m.get('yes_ask_dollars'),
        m.get('last_price'), m.get('yes_bid'), m.get('yes_ask')
    )
    prev = cents_to_prob(m.get('previous_price_dollars'), m.get('previous_yes_bid_dollars'), m.get('previous_yes_ask_dollars'))
    if prev:
        ch24 = round(prob - prev, 1)
    else:
        ch24 = round(f(m.get('price_delta_24h') or m.get('last_price_delta_24h') or m.get('change_24h') or m.get('one_day_price_change')), 1)
        # Some Kalshi mirrors expose raw deltas as dollars instead of percentage points.
        if abs(ch24) <= 1 and ch24 != 0:
            ch24 *= 100
    vol24 = f(m.get('volume_24h_fp') or m.get('volume_24h') or m.get('volume24h') or m.get('daily_volume') or 0)
    vol = f(m.get('volume_fp') or m.get('volume') or m.get('volume_dollars') or vol24)
    liq = max(f(m.get('liquidity_dollars') or m.get('liquidity') or 0), f(m.get('open_interest_fp') or m.get('open_interest') or 0), f(m.get('notional_value') or 0))
    cat = str(m.get('category') or m.get('category_name') or get_category_text(q, 'MARKET')).upper()
    ticker = str(m.get('ticker') or m.get('market_ticker') or q)
    updated = m.get('updated_time') or m.get('last_updated_time')
    stale_penalty = freshness_penalty(updated)
    return {
        'source':'Kalshi', 'sourceLogo':'K', 'category':cat,
        'signalType': signal_type(prob, ch24), 'topicKey': topic_key(q),
        'previousProbability24h': previous_prob(prob, ch24), 'question':q,
        'headline': headline(q, prob, ch24), 'probability':prob, 'change24h':ch24,
        'change1h':0, 'change7d':0, 'volume24h':fmt_money(vol24), 'volume':fmt_money(vol),
        'liquidity':fmt_money(liq), 'url':kalshi_url(m), 'slug':'kalshi-' + ticker,
        'marketScore': score_base(prob, ch24, max(vol24, vol), liq) + 18 - stale_penalty, 'score': score_base(prob, ch24, max(vol24, vol), liq) + 18 - stale_penalty,
        'series': fake_series(prob, ch24, 0), 'seriesIsReal': False, 'seriesSource':'synthetic_trend_from_24h_change', 'updatedAt':updated, 'sourceFreshnessHours': source_age_hours(updated), 'sourceIsStale': stale_penalty >= 45
    }


def diversify(items, limit, max_per_topic=2):
    picked, counts = [], {}
    for it in items:
        key = it.get('topicKey') or topic_key(it.get('question', ''))
        if counts.get(key, 0) >= max_per_topic:
            continue
        picked.append(it)
        counts[key] = counts.get(key, 0) + 1
        if len(picked) >= limit:
            return picked
    for it in items:
        if it not in picked:
            picked.append(it)
            if len(picked) >= limit:
                break
    return picked

def diversify_strict(items, limit, max_per_topic=1, initial_counts=None):
    picked, counts = [], dict(initial_counts or {})
    for it in items:
        key = it.get('topicKey') or topic_key(it.get('question', ''))
        if counts.get(key, 0) >= max_per_topic:
            continue
        picked.append(it)
        counts[key] = counts.get(key, 0) + 1
        if len(picked) >= limit:
            break
    return picked


def topic_limit(name, default):
    try:
        return max(1, int(CURATION.get('topic_limits', {}).get(name, default)))
    except Exception:
        return default


def is_serious_frontpage_item(item):
    text = category_from_item_text(item)
    if WEIRD_RE.search(text):
        return False
    cat = str(item.get('category') or '').upper()
    return cat not in {'SPORTS', 'CULTURE'}


def safe_slug(value):
    slug = re.sub(r'[^a-z0-9-]+', '-', str(value or '').lower()).strip('-')
    return slug[:140] or 'market-story'


def story_file_name(item):
    return f"{safe_slug(item.get('slug') or item.get('headline') or item.get('question'))}.html"


def story_href(item):
    return f"stories/{story_file_name(item)}"


def story_page_href(item):
    return story_file_name(item)


def source_href(item):
    return str(item.get('url') or '#')


def validate_package(package):
    required_top = ['generated_at', 'sources', 'lead', 'hot', 'sharp_moves', 'high_probability']
    missing = [k for k in required_top if k not in package]
    if missing:
        raise ValueError(f'missing data.json keys: {missing}')
    for field in ['headline', 'probability', 'change24h', 'source', 'url', 'slug']:
        if field not in package['lead']:
            raise ValueError(f'lead missing field: {field}')
    return True


def atomic_write_json(path, payload):
    validate_package(payload)
    tmp = Path(str(path) + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    os.replace(tmp, path)


def story_context(item):
    move = f(item.get('change24h', 0))
    if abs(move) >= 8:
        return 'The notable signal is the repricing itself: traders changed the market-implied probability materially over the last 24 hours.'
    if f(item.get('probability')) >= 75:
        return 'The market is leaning toward this outcome, but the remaining uncertainty is still large enough to track catalysts.'
    if f(item.get('probability')) <= 15:
        return 'This remains a tail scenario. PMN tracks it because market attention and liquidity can still reveal useful risk sentiment.'
    return 'The signal sits in the uncertain middle of the board, where market pricing can move quickly as new information arrives.'


def story_subtitle(item):
    move = f(item.get('change24h'))
    prob = f(item.get('probability'))
    direction = 'higher' if move > 0 else 'lower' if move < 0 else 'flat'
    return f'{item.get("source", "Market")} prices the outcome at {prob:.0f}% with the 24-hour move {direction} by {abs(move):.1f} points.'


def story_history_block(item):
    real = item.get('seriesIsReal') is True
    series = item.get('series') if isinstance(item.get('series'), list) else []
    if not real or len(series) < 4:
        source = html.escape(str(item.get('seriesSource') or 'source feed unavailable'))
        return f'''<section class="story-history"><h2>Market History</h2><p>Real probability history is not available for this market refresh. PMN marks this explicitly instead of presenting synthetic movement as source history.</p><p>Series status: {source}</p></section>'''
    vals = [max(0, min(100, f(v))) for v in series]
    width, height, pad = 300, 120, 10
    points = []
    for i, val in enumerate(vals):
        x = pad + i * (width - pad * 2) / max(1, len(vals) - 1)
        y = height - pad - (val / 100) * (height - pad * 2)
        points.append(f'{x:.1f},{y:.1f}')
    color = '#10b981' if f(item.get('change24h')) >= 0 else '#ef4444'
    return f'''<section class="story-history"><h2>Market History</h2><svg viewBox="0 0 {width} {height}" role="img" aria-label="Real probability history"><polyline points="10,{height - pad} {width - pad},{height - pad}" fill="none" stroke="var(--line)" stroke-width="1"/><polyline points="{' '.join(points)}" fill="none" stroke="{color}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg><p>Real source-provided probability history.</p></section>'''


def package_story_items(package):
    seen = set()
    for key in ['lead', 'hot', 'sharp_moves', 'high_probability', 'tail_risks', 'mild', 'kalshi_markets']:
        group = package.get(key)
        items = [group] if isinstance(group, dict) else (group or [])
        for item in items:
            if not item:
                continue
            item_key = item.get('slug') or item.get('url') or item.get('headline') or item.get('question')
            if item_key in seen:
                continue
            seen.add(item_key)
            yield item


def pick_related_stories(item, candidates, limit=5):
    base_topic = item.get('topicKey') or topic_key(item.get('question', ''))
    base_category = str(item.get('category') or '')
    ranked = []
    for candidate in candidates:
        if candidate.get('slug') == item.get('slug'):
            continue
        candidate_topic = candidate.get('topicKey') or topic_key(candidate.get('question', ''))
        score = (
            candidate_topic == base_topic,
            str(candidate.get('category') or '') == base_category,
            abs(f(candidate.get('change24h'))),
            f(candidate.get('editorialScore', candidate.get('score', 0))),
        )
        ranked.append((score, candidate))
    ranked.sort(key=lambda row: row[0], reverse=True)
    return [candidate for _, candidate in ranked[:limit]]


def write_story_page(item, related):
    filename = story_file_name(item)
    title = html.escape(str(item.get('headline') or 'Market signal'))
    subtitle = html.escape(story_subtitle(item))
    question = html.escape(str(item.get('question') or ''))
    source = html.escape(str(item.get('source') or 'Market'))
    source_url = html.escape(source_href(item), quote=True)
    topic = html.escape(str(item.get('topicKey') or 'market').replace('-', ' ').upper())
    volume = html.escape(str(item.get('volume24h') or 'n/a'))
    liquidity = html.escape(str(item.get('liquidity') or 'n/a'))
    history_block = story_history_block(item)
    related_items = pick_related_stories(item, related, limit=5)
    related_links = '\n'.join(
        f'<li><a href="{html.escape(story_page_href(x), quote=True)}">{html.escape(str(x.get("headline") or x.get("question") or "Related market"))}</a> <span>{html.escape(str(x.get("probability", "")))}%</span></li>'
        for x in related_items
    )
    body = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — PredictionMarketNews</title><meta name="description" content="Market-implied probability story from PredictionMarketNews.">
<link rel="stylesheet" href="../assets/styles.css?v=20260521-terminal-95"></head>
<body><main class="story-shell"><article class="story-panel">
<section class="story-main">
<a class="story-kicker" href="../index.html">&larr; PredictionMarketNews</a>
<h1 class="story-title">{title}</h1>
<p class="story-copy">{subtitle}</p>
<p class="story-copy">{html.escape(story_context(item))}</p>
<div class="story-question"><strong>Source market:</strong> {question}</div>
<p class="story-copy"><strong>Caveat:</strong> Prediction-market odds are live market-implied probabilities, not certainty and not trading advice.</p>
<h2 class="related-title">Related market signals</h2><ul class="related">{related_links}</ul>
</section>
<aside class="story-aside">
<div class="story-stat"><div><span>Market-implied odds</span><b>{html.escape(str(item.get('probability')))}%</b></div><div><span>24h move</span><b>{f(item.get('change24h')):+.1f} pts</b></div><div><span>Topic</span><b>{topic}</b></div><div><span>24h volume</span><b>{volume}</b></div><div><span>Liquidity</span><b>{liquidity}</b></div><div><span>Source</span><b>{source}</b></div></div>
{history_block}
<a class="source-cta" href="{source_url}" target="_blank" rel="noopener">Open source market</a>
</aside>
</article></main></body></html>'''
    (STORIES / filename).write_text(body, encoding='utf-8')


def write_story_pages(package):
    selected = list(package_story_items(package))
    for old in STORIES.glob('*.html'):
        if old.name.startswith(('poly-', 'kalshi-', 'market-story')):
            old.unlink()
    for item in selected:
        item['storyUrl'] = story_href(item)
    for item in selected:
        write_story_page(item, selected)
    return len(selected)


def main():
    if os.environ.get('PMN_USE_SOURCE_LAYER') == '1' or os.environ.get('PMN_USE_SIGNAL_ENGINE') == '1' or os.environ.get('PMN_USE_PUBLISHER') == '1':
        from pmn.orchestrator.runner import run_once
        from pmn.publish.dashboard import publish_dashboard_state
        from pmn.storage.db import connect, default_db_path, init_db

        init_db(default_db_path()).close()
        results = run_once()
        conn = connect(default_db_path())
        try:
            dashboard_path = publish_dashboard_state(conn)
            conn.commit()
        finally:
            conn.close()
        print('PMN backend orchestrator cycle complete')
        print(json.dumps({'results': results, 'dashboard': str(dashboard_path)}, ensure_ascii=False, default=str, indent=2))
        return

    print('WARNING: running legacy monolith fallback. Production should use: python3 -m pmn.orchestrator.cli run-once')
    poly_raw = fetch_polymarket()
    kalshi_raw = fetch_kalshi()
    galaxy_research = fetch_galaxy_research()

    items = []
    for m in poly_raw:
        if not m.get('slug') or m.get('closed') or not m.get('active'):
            continue
        if f(m.get('liquidityNum') or m.get('liquidity')) < 50:
            continue
        items.append(poly_item(m))

    for m in kalshi_raw:
        status = str(m.get('status') or m.get('market_status') or 'open').lower()
        if status and status not in ('open', 'active', 'initialized'):
            continue
        it = kalshi_item(m)
        if it['probability'] <= 0:
            continue
        items.append(it)

    seen = set(); clean = []
    for it in sorted(items, key=lambda x:x['score'], reverse=True):
        key = re.sub(r'[^a-z0-9 ]','', (it['source'] + ' ' + it['question']).lower())[:90]
        if key in seen: continue
        seen.add(key); clean.append(it)

    items = [x for x in clean[:160] if not low_quality_question(x.get('question')) and not low_quality_question(x.get('headline'))]
    # Editorial scoring is applied after basic cleaning so cluster novelty can demote repeats.
    topic_seen = {}
    for it in sorted(items, key=lambda x:x.get('marketScore', x.get('score', 0)), reverse=True):
        editorial_score(it, topic_seen)
        key = it.get('topicKey') or topic_key(it.get('question',''))
        topic_seen[key] = topic_seen.get(key, 0) + 1
    items = sorted(items, key=lambda x:x['editorialScore'], reverse=True)[:120]
    curated = [x for x in items if 3 < x['probability'] < 97 and not x.get('sourceIsStale') and x['editorialScore'] >= 35]
    if not curated:
        curated = [x for x in items if 3 < x['probability'] < 97 and not x.get('sourceIsStale')]
    if not curated:
        curated = items
    if not curated:
        raise SystemExit('No PMN market data available from configured backends')

    lead_topic_limit = topic_limit('homepage_lead_pool_max_per_topic', 1)
    breaking_topic_limit = topic_limit('breaking_max_per_topic', 1)
    trending_topic_limit = topic_limit('trending_max_per_topic', 1)
    browse_topic_limit = topic_limit('browse_default_max_per_topic', 4)

    lead_candidates = [x for x in curated if is_serious_frontpage_item(x) and 10 <= x['probability'] <= 90]
    lead_pool = diversify_strict(lead_candidates, 12, max_per_topic=lead_topic_limit) or diversify_strict([x for x in curated if is_serious_frontpage_item(x)], 12, max_per_topic=lead_topic_limit) or diversify_strict(curated, 12, max_per_topic=lead_topic_limit)
    lead = sorted(lead_pool, key=lambda x:x['editorialScore'], reverse=True)[0]
    hot_candidates = [x for x in curated if x['slug'] != lead['slug']]
    lead_topic = lead.get('topicKey') or topic_key(lead.get('question', ''))
    hot = [lead] + diversify_strict(sorted([x for x in hot_candidates if is_serious_frontpage_item(x)], key=lambda x:x['editorialScore'], reverse=True), 13, max_per_topic=trending_topic_limit, initial_counts={lead_topic: 1})
    sharp = diversify_strict(sorted([x for x in items if abs(x['change24h']) >= 2 and 2 < x['probability'] < 98 and not x.get('sourceIsStale') and is_serious_frontpage_item(x)], key=lambda x:(x['editorialScore'], abs(x['change24h'])), reverse=True), 10, max_per_topic=breaking_topic_limit)
    high = diversify_strict([x for x in items if 70 <= x['probability'] < 98 and not x.get('sourceIsStale') and is_serious_frontpage_item(x)], 8, max_per_topic=trending_topic_limit)
    tail = diversify_strict([x for x in items if 5 <= x['probability'] <= 15 and not x.get('sourceIsStale') and x['editorialScore'] >= 30 and is_serious_frontpage_item(x)], 8, max_per_topic=trending_topic_limit)
    mild = diversify([x for x in items if x not in hot and x not in sharp], 20, max_per_topic=browse_topic_limit)
    kalshi_markets = [x for x in items if x['source'] == 'Kalshi'][:30]

    sources = sorted({x['source'] for x in items} | {'Polymarket', 'Kalshi'})
    package = {
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source_note': 'Public Polymarket + Kalshi market data where reachable; Galaxy Research prediction-market topic feed for context. No secrets used.',
        'sources': sources,
        'backend_status': fetch_notes,
        'research_notes': galaxy_research,
        'lead': lead,
        'hot': hot,
        'sharp_moves': sharp,
        'high_probability': high,
        'tail_risks': tail,
        'mild': mild,
        'kalshi_markets': kalshi_markets,
    }
    story_count = write_story_pages(package)
    atomic_write_json(BASE/'data.json', package)

    x = f"""{lead['headline']}\n\nCurrent market-implied probability: {lead['probability']}% ({lead['change24h']:+.1f} pts / 24h).\n\nThis is not certainty — it is how traders are pricing the outcome right now.\n\nPMN story: {story_href(lead)}\nSource: {lead['source']}\n{lead['url']}\n"""
    (OUT/'latest_x_draft.txt').write_text(x, encoding='utf-8')
    (OUT/'refresh.log').write_text('\n'.join(fetch_notes) + '\n', encoding='utf-8')
    print('wrote data.json with', len(items), 'markets from', ', '.join(sources))
    print('generated story pages:', story_count)
    print('research notes:', len(galaxy_research))
    print('lead:', lead['headline'])
    print('url:', lead['url'])
    for n in fetch_notes:
        print('-', n)

    # Optional: write snapshots to SQLite for the always-on pipeline.
    # Enabled only when PMN_WRITE_SNAPSHOTS=1 so normal runs are unchanged.
    if os.environ.get('PMN_WRITE_SNAPSHOTS') == '1':
        try:
            from pmn.storage.db import init_db
            from pmn.storage.snapshots import write_market_snapshot, record_source_success
            db_path = os.environ.get('PMN_DB_PATH')
            conn = init_db(db_path)
            observed_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            snapshot_count = 0
            skipped_count = 0
            for it in items:
                try:
                    write_market_snapshot(conn, it, observed_at=observed_at)
                    snapshot_count += 1
                except Exception:
                    skipped_count += 1
                    fetch_notes.append(f"snapshot skipped: {str(it.get('slug') or it.get('question') or 'unknown')[:120]}")
            if poly_raw:
                record_source_success(conn, 'Polymarket', count=len(poly_raw))
            if kalshi_raw:
                record_source_success(conn, 'Kalshi', count=len(kalshi_raw))
            if galaxy_research:
                record_source_success(conn, 'Galaxy Research', count=len(galaxy_research))
            conn.commit()
            conn.close()
            print('snapshots written:', snapshot_count, 'skipped:', skipped_count)
        except Exception as e:
            print('snapshot write skipped:', e)


if __name__ == '__main__':
    main()
