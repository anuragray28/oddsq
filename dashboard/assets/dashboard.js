(async function() {
  const STATE_URL = '../out/dashboard/state.json';

  let state = { signals: [], sources: [], publishing: { stories: [], social_posts: [] }, api: { keys: [], usage_summary: [] }, training: {} };

  async function loadState() {
    try {
      const res = await fetch(STATE_URL);
      if (!res.ok) throw new Error('Failed to load state');
      state = await res.json();
      render();
    } catch (e) {
      console.error('Dashboard load error:', e);
      document.getElementById('system-status').textContent = 'OFFLINE';
      document.getElementById('system-status').className = 'status degraded';
    }
  }

  function fmtNum(n) {
    if (n == null) return '-';
    if (n >= 1e9) return (n / 1e9).toFixed(1) + 'B';
    if (n >= 1e6) return (n / 1e6).toFixed(1) + 'M';
    if (n >= 1e3) return (n / 1e3).toFixed(1) + 'K';
    return n.toString();
  }

  function render() {
    document.getElementById('generated-at').textContent = state.generated_at || '--';
    const statusEl = document.getElementById('system-status');
    statusEl.textContent = state.status || 'unknown';
    statusEl.className = 'status ' + (state.status === 'healthy' ? 'healthy' : 'degraded');

    populateFilters();
    renderSignals();
    renderSources();
    renderPublishing();
    renderAPI();
    renderTraining();
  }

  function populateFilters() {
    const sourceSet = new Set(state.signals.map(s => s.source).filter(Boolean));
    const catSet = new Set(state.signals.map(s => s.category).filter(Boolean));
    const sSel = document.getElementById('filter-source');
    const cSel = document.getElementById('filter-category');
    [...sourceSet].sort().forEach(v => { if (!sSel.querySelector(`[value="${v}"]`)) { const o = document.createElement('option'); o.value = v; o.textContent = v; sSel.appendChild(o); } });
    [...catSet].sort().forEach(v => { if (!cSel.querySelector(`[value="${v}"]`)) { const o = document.createElement('option'); o.value = v; o.textContent = v; cSel.appendChild(o); } });
  }

  function renderSignals() {
    const sourceFilter = document.getElementById('filter-source').value;
    const catFilter = document.getElementById('filter-category').value;
    const scoreFilter = parseInt(document.getElementById('filter-score').value, 10) || 0;
    const seriousOnly = document.getElementById('filter-serious').checked;

    let rows = state.signals.filter(s => {
      if (sourceFilter && s.source !== sourceFilter) return false;
      if (catFilter && s.category !== catFilter) return false;
      if ((s.editorial_score || 0) < scoreFilter) return false;
      if (seriousOnly) {
        const q = (s.question || '').toLowerCase();
        const bad = /\b(nba|nhl|mlb|ufc|soccer|football|spencer pratt|celebrity|kiss|weird)\b/;
        if (bad.test(q)) return false;
      }
      return true;
    });

    const tbody = document.getElementById('signals-body');
    tbody.innerHTML = rows.map(s => {
      const delta = s.delta_points || 0;
      const deltaCls = delta > 0 ? 'up' : delta < 0 ? 'down' : '';
      const headline = s.headline || s.question || s.slug || 'Untitled';
      return `<tr>
        <td>${escapeHtml(headline)}</td>
        <td>${escapeHtml(s.source || '-')}</td>
        <td>${s.editorial_score != null ? s.editorial_score.toFixed(0) : '-'}</td>
        <td>${s.current_probability != null ? s.current_probability.toFixed(0) + '%' : '-'}</td>
        <td class="${deltaCls}">${delta > 0 ? '+' : ''}${delta.toFixed(0)}</td>
        <td>${fmtNum(s.volume_24h)}</td>
        <td>${escapeHtml(s.cluster_key || '-')}</td>
      </tr>`;
    }).join('');
  }

  function renderSources() {
    const tbody = document.getElementById('sources-body');
    tbody.innerHTML = state.sources.map(s => `<tr>
      <td>${escapeHtml(s.source)}</td>
      <td class="${s.status === 'healthy' ? 'up' : 'down'}">${s.status}</td>
      <td>${s.last_success_at || '-'}</td>
      <td>${s.last_failure_at || '-'}</td>
      <td>${s.last_count != null ? s.last_count : '-'}</td>
    </tr>`).join('');
  }

  function renderPublishing() {
    const stories = state.publishing.stories || [];
    document.getElementById('stories-list').innerHTML = stories.slice(0, 10).map(s =>
      `<li><strong>${escapeHtml(s.headline || 'Untitled')}</strong> <span style="color:#888">${s.status}</span></li>`
    ).join('') || '<li>No stories</li>';

    const social = state.publishing.social_posts || [];
    const pending = social.filter(s => s.approval_status === 'pending').length;
    document.getElementById('social-list').innerHTML =
      `<li>Pending: ${pending}</li>` +
      social.slice(0, 8).map(s => `<li>${escapeHtml(s.x_text?.slice(0, 60) || '...')} <span style="color:#888">${s.approval_status}</span></li>`).join('');
  }

  function renderAPI() {
    document.getElementById('api-keys-body').innerHTML = (state.api.keys || []).map(k => `<tr>
      <td>${escapeHtml(k.key_id)}</td>
      <td>${escapeHtml(k.name || '-')}</td>
      <td>${escapeHtml(k.tier)}</td>
      <td class="${k.status === 'active' ? 'up' : 'down'}">${k.status}</td>
    </tr>`).join('') || '<tr><td colspan="4">No keys</td></tr>';

    document.getElementById('api-usage-body').innerHTML = (state.api.usage_summary || []).map(u => `<tr>
      <td>${escapeHtml(u.key_id || '-')}</td>
      <td>${escapeHtml(u.endpoint)}</td>
      <td>${u.status_code}</td>
      <td>${u.cnt}</td>
    </tr>`).join('') || '<tr><td colspan="4">No usage</td></tr>';
  }

  function renderTraining() {
    const report = state.training.latest_eval;
    const el = document.getElementById('eval-report');
    if (report) {
      el.textContent = JSON.stringify(report, null, 2);
    } else {
      el.textContent = 'No eval report found.';
    }
  }

  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  // Event listeners for filters
  ['filter-source', 'filter-category', 'filter-score', 'filter-serious'].forEach(id => {
    document.getElementById(id).addEventListener('change', renderSignals);
  });

  loadState();
  setInterval(loadState, 30000);
})();
