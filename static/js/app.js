/**
 * FX SMART SHIELD - Frontend Application Logic
 * Integrates TradingView Lightweight Charts, Live API polling,
 * Signal analysis, Domestic FX Manual Order Guide, Paper Trading, and Backtesting.
 */

// Application State
const state = {
  currentMarket: 'all', // 'all', 'forex', 'crypto'
  currentSymbol: 'EUR/AUD',
  currentTimeframe: '1h',
  riskPct: 1.5,
  posFilter: 'all', // 'all', 'forex', 'crypto'
  cachedPortfolio: null,
  showEMA: true,
  showBB: true,
  charts: {
    main: null,
    candleSeries: null,
    ema20Series: null,
    ema50Series: null,
    ema200Series: null,
    bbUpperSeries: null,
    bbLowerSeries: null,
    macd: null,
    macdLine: null,
    macdSignal: null,
    macdHist: null,
    rsi: null,
    rsiLine: null
  },
  lastSignalData: null,
  pollTimer: null
};

// ==========================================================================
// Initialization
// ==========================================================================
document.addEventListener('DOMContentLoaded', () => {
  initCharts();
  setupEventListeners();
  switchMarket('all', true, true);
  loadInitialData();

  // Auto-refresh every 30 seconds
  state.pollTimer = setInterval(() => {
    refreshAllData(false);
  }, 30000);
});

// ==========================================================================
// Lightweight Charts Setup
// ==========================================================================
function initCharts() {
  const chartBox = document.getElementById('candlestick-chart-box');
  const macdBox = document.getElementById('macd-chart-box');
  const rsiBox = document.getElementById('rsi-chart-box');

  const commonOptions = {
    layout: {
      background: { color: '#0d111a' },
      textColor: '#94a3b8',
      fontSize: 11,
      fontFamily: "'JetBrains Mono', 'Inter', monospace",
    },
    grid: {
      vertLines: { color: 'rgba(255, 255, 255, 0.04)' },
      horzLines: { color: 'rgba(255, 255, 255, 0.04)' },
    },
    crosshair: {
      mode: LightweightCharts.CrosshairMode.Normal,
      vertLine: { color: 'rgba(56, 189, 248, 0.4)', width: 1, style: 2 },
      horzLine: { color: 'rgba(56, 189, 248, 0.4)', width: 1, style: 2 },
    },
    timeScale: {
      borderColor: 'rgba(255, 255, 255, 0.08)',
      timeVisible: true,
      secondsVisible: false,
    },
  };

  // 1. Main Candlestick Chart
  state.charts.main = LightweightCharts.createChart(chartBox, {
    ...commonOptions,
    rightPriceScale: {
      borderColor: 'rgba(255, 255, 255, 0.08)',
      autoScale: true,
    },
  });

  // Candlestick Series
  state.charts.candleSeries = state.charts.main.addCandlestickSeries({
    upColor: '#10b981',
    downColor: '#f43f5e',
    borderVisible: false,
    wickUpColor: '#10b981',
    wickDownColor: '#f43f5e',
  });

  // EMA Series
  state.charts.ema20Series = state.charts.main.addLineSeries({
    color: '#38bdf8', // Cyan
    lineWidth: 1.5,
    title: 'EMA 20',
  });

  state.charts.ema50Series = state.charts.main.addLineSeries({
    color: '#fbbf24', // Yellow/Gold
    lineWidth: 1.5,
    title: 'EMA 50',
  });

  state.charts.ema200Series = state.charts.main.addLineSeries({
    color: '#a855f7', // Purple
    lineWidth: 2,
    title: 'EMA 200 (長期)',
  });

  // Bollinger Bands
  state.charts.bbUpperSeries = state.charts.main.addLineSeries({
    color: 'rgba(99, 102, 241, 0.5)',
    lineWidth: 1,
    lineStyle: 2,
    title: 'BB+2σ',
  });
  state.charts.bbLowerSeries = state.charts.main.addLineSeries({
    color: 'rgba(99, 102, 241, 0.5)',
    lineWidth: 1,
    lineStyle: 2,
    title: 'BB-2σ',
  });

  // 2. MACD Sub-Chart
  state.charts.macd = LightweightCharts.createChart(macdBox, {
    ...commonOptions,
    rightPriceScale: {
      borderColor: 'rgba(255, 255, 255, 0.08)',
      scaleMargins: { top: 0.1, bottom: 0.1 },
    },
  });

  state.charts.macdHist = state.charts.macd.addHistogramSeries({
    priceFormat: { type: 'volume' },
  });
  state.charts.macdLine = state.charts.macd.addLineSeries({
    color: '#38bdf8',
    lineWidth: 1.5,
    title: 'MACD',
  });
  state.charts.macdSignal = state.charts.macd.addLineSeries({
    color: '#f97316',
    lineWidth: 1.5,
    title: 'Signal',
  });

  // 3. RSI Sub-Chart
  state.charts.rsi = LightweightCharts.createChart(rsiBox, {
    ...commonOptions,
    rightPriceScale: {
      borderColor: 'rgba(255, 255, 255, 0.08)',
      scaleMargins: { top: 0.1, bottom: 0.1 },
    },
  });

  state.charts.rsiLine = state.charts.rsi.addLineSeries({
    color: '#ec4899',
    lineWidth: 1.5,
    title: 'RSI(14)',
  });

  // Horizontal threshold lines for RSI (70, 50, 30)
  state.charts.rsiLine.createPriceLine({
    price: 70,
    color: 'rgba(244, 63, 94, 0.6)',
    lineWidth: 1,
    lineStyle: 2,
    axisLabelVisible: true,
    title: '過熱 70',
  });
  state.charts.rsiLine.createPriceLine({
    price: 50,
    color: 'rgba(255, 255, 255, 0.2)',
    lineWidth: 1,
    lineStyle: 3,
    axisLabelVisible: false,
  });
  state.charts.rsiLine.createPriceLine({
    price: 30,
    color: 'rgba(16, 185, 129, 0.6)',
    lineWidth: 1,
    lineStyle: 2,
    axisLabelVisible: true,
    title: '底値 30',
  });

  // Sync Crosshairs & TimeScale between Main, MACD and RSI
  state.charts.main.timeScale().subscribeVisibleLogicalRangeChange(range => {
    state.charts.macd.timeScale().setVisibleLogicalRange(range);
    state.charts.rsi.timeScale().setVisibleLogicalRange(range);
  });
  state.charts.macd.timeScale().subscribeVisibleLogicalRangeChange(range => {
    state.charts.main.timeScale().setVisibleLogicalRange(range);
    state.charts.rsi.timeScale().setVisibleLogicalRange(range);
  });
  state.charts.rsi.timeScale().subscribeVisibleLogicalRangeChange(range => {
    state.charts.main.timeScale().setVisibleLogicalRange(range);
    state.charts.macd.timeScale().setVisibleLogicalRange(range);
  });

  // Responsive Resize
  const resizeObserver = new ResizeObserver(() => {
    if (chartBox.clientWidth) {
      state.charts.main.applyOptions({ width: chartBox.clientWidth, height: chartBox.clientHeight });
    }
    if (macdBox.clientWidth) {
      state.charts.macd.applyOptions({ width: macdBox.clientWidth, height: macdBox.clientHeight });
    }
    if (rsiBox.clientWidth) {
      state.charts.rsi.applyOptions({ width: rsiBox.clientWidth, height: rsiBox.clientHeight });
    }
  });

  resizeObserver.observe(chartBox);
  resizeObserver.observe(macdBox);
  resizeObserver.observe(rsiBox);
}

// ==========================================================================
// Event Listeners
// ==========================================================================
function setupEventListeners() {
  // Market Category Tabs (FX vs Crypto vs All)
  document.querySelectorAll('#market-tabs .market-nav-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      switchMarket(tab.dataset.market);
    });
  });

  // Pair Selector buttons
  document.querySelectorAll('#pair-selector .pair-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      selectPair(btn.dataset.symbol);
    });
  });

  // Position Filter Chips (All vs Forex vs Crypto)
  document.querySelectorAll('#pos-filter-chips .filter-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      document.querySelectorAll('#pos-filter-chips .filter-chip').forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      state.posFilter = chip.dataset.filter;
      renderFilteredPositions();
    });
  });

  // Timeframe selector
  document.querySelectorAll('#timeframe-selector .seg-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#timeframe-selector .seg-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.currentTimeframe = btn.dataset.tf;
      loadPairData();
    });
  });

  // Indicator Toggles
  const emaToggle = document.getElementById('toggle-ema');
  emaToggle.addEventListener('click', () => {
    state.showEMA = !state.showEMA;
    emaToggle.classList.toggle('active', state.showEMA);
    state.charts.ema20Series.applyOptions({ visible: state.showEMA });
    state.charts.ema50Series.applyOptions({ visible: state.showEMA });
    state.charts.ema200Series.applyOptions({ visible: state.showEMA });
  });

  const bbToggle = document.getElementById('toggle-bb');
  bbToggle.addEventListener('click', () => {
    state.showBB = !state.showBB;
    bbToggle.classList.toggle('active', state.showBB);
    state.charts.bbUpperSeries.applyOptions({ visible: state.showBB });
    state.charts.bbLowerSeries.applyOptions({ visible: state.showBB });
  });

  // Sidebar Tab Switcher
  document.querySelectorAll('.sidebar-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.sidebar-tab').forEach(t => t.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
      tab.classList.add('active');
      document.getElementById(tab.dataset.tab).classList.add('active');
    });
  });

  // Refresh All Button
  document.getElementById('btn-refresh-all').addEventListener('click', () => {
    refreshAllData(true);
  });

  // Copy Order Guide to Clipboard
  document.getElementById('btn-copy-order').addEventListener('click', copyOrderToClipboard);

  // Quick Paper Order Button
  document.getElementById('btn-paper-quick-order').addEventListener('click', placeQuickPaperOrder);

  // Reset Account Button
  document.getElementById('btn-reset-account').addEventListener('click', resetPaperAccount);

  // Backtest Run Button
  document.getElementById('btn-run-backtest').addEventListener('click', runBacktestSimulation);

  // Notification Modal Controls
  setupNotificationModal();
}

// Helper to identify asset class
function getAssetType(symbol) {
  if (['ADA/USDT', 'SOL/USDT', 'XRP/USDT', 'BNB/USDT'].includes(symbol) || symbol.includes('USDT')) {
    return 'crypto';
  }
  if (['SILVER', 'US500', 'US30', 'BRENT', 'US100'].includes(symbol)) {
    return 'cfd';
  }
  return 'forex';
}

// Switch Market Mode (forex / crypto / cfd / all)
function switchMarket(market, force = false, skipFetch = false) {
  if (!force && state.currentMarket === market) return;
  state.currentMarket = market;

  // 1. Update Market Tabs active state
  document.querySelectorAll('#market-tabs .market-nav-tab').forEach(t => {
    t.classList.toggle('active', t.dataset.market === market);
  });

  // 2. Update Overview Board title and icons
  const titleEl = document.getElementById('overview-board-title-text');
  const iconEl = document.getElementById('overview-icon');
  const boardGrid = document.getElementById('all-pairs-board');

  boardGrid.className = 'overview-cards-grid';

  if (market === 'crypto') {
    if (titleEl) titleEl.textContent = '暗号資産 (Crypto) リアルタイム・ステータス一括モニター（1時間足・低リスク判定）';
    if (iconEl) iconEl.className = 'fa-brands fa-bitcoin text-amber';
    boardGrid.classList.add('grid-4');
  } else if (market === 'cfd') {
    if (titleEl) titleEl.textContent = 'CFD (商品・指数先物) リアルタイム・ステータス一括モニター（1時間足・低リスク判定）';
    if (iconEl) iconEl.className = 'fa-solid fa-gem text-emerald';
    boardGrid.classList.add('grid-5');
  } else if (market === 'all') {
    if (titleEl) titleEl.textContent = '全市場マルチ表示（FX・暗号資産・CFD 14銘柄一括モニター）';
    if (iconEl) iconEl.className = 'fa-solid fa-layer-group text-cyan';
    boardGrid.classList.add('grid-13');
  } else {
    if (titleEl) titleEl.textContent = 'FX全銘柄リアルタイム・ステータス一括モニター（1時間足・低リスク判定）';
    if (iconEl) iconEl.className = 'fa-solid fa-globe text-cyan';
    boardGrid.classList.add('grid-4');
  }

  // 3. Update Pair Selector buttons visibility
  document.querySelectorAll('#pair-selector .pair-btn').forEach(btn => {
    const asset = btn.dataset.asset;
    if (market === 'all') {
      btn.style.display = 'inline-flex';
    } else {
      btn.style.display = (asset === market) ? 'inline-flex' : 'none';
    }
  });

  // 4. Ensure currentSymbol matches the market
  const currentAsset = getAssetType(state.currentSymbol);
  if (market === 'crypto' && currentAsset !== 'crypto') {
    selectPair('ADA/USDT');
  } else if (market === 'cfd' && currentAsset !== 'cfd') {
    selectPair('SILVER');
  } else if (market === 'forex' && currentAsset !== 'forex') {
    selectPair('EUR/AUD');
  }

  // 5. Refresh market summary
  if (!skipFetch) {
    fetchMarketSummary();
  }
}
window.switchMarket = switchMarket;

// ==========================================================================
// Data Fetching & Rendering
// ==========================================================================
async function loadInitialData() {
  await Promise.all([
    fetchMarketSummary(),
    loadPairData(),
    fetchPortfolio(),
    fetchNotificationConfig()
  ]);
}

async function refreshAllData(showToast = false) {
  try {
    await Promise.all([
      fetchMarketSummary(),
      loadPairData(),
      fetchPortfolio()
    ]);
    if (showToast) {
      showToastMessage('最新レート・シグナルに更新しました', 'success');
    }
  } catch (err) {
    console.error(err);
    if (showToast) {
      showToastMessage('データ更新に失敗しました', 'error');
    }
  }
}

async function loadPairData() {
  const loader = document.getElementById('chart-loader');
  loader.style.opacity = '1';
  loader.style.pointerEvents = 'all';

  try {
    await Promise.all([
      fetchOHLCVAndIndicators(),
      fetchSignal()
    ]);
  } catch (err) {
    console.error('Error loading pair data:', err);
  } finally {
    loader.style.opacity = '0';
    loader.style.pointerEvents = 'none';
  }
}

// Global Pair Selection Handler
function selectPair(symbol) {
  if (state.currentSymbol === symbol) return;

  const targetAsset = getAssetType(symbol);
  if (state.currentMarket !== 'all' && state.currentMarket !== targetAsset) {
    state.currentSymbol = symbol;
    switchMarket(targetAsset);
    return;
  }

  state.currentSymbol = symbol;

  // 1. Update pair selector buttons
  document.querySelectorAll('#pair-selector .pair-btn').forEach(b => {
    b.classList.toggle('active', b.dataset.symbol === symbol);
  });

  // 2. Update ticker bar active state
  document.querySelectorAll('#ticker-bar .ticker-item').forEach(el => {
    el.classList.toggle('active', el.dataset.symbol === symbol);
  });

  // 3. Update overview board cards
  document.querySelectorAll('#all-pairs-board .overview-card').forEach(card => {
    card.classList.toggle('active', card.dataset.symbol === symbol);
  });

  // 4. Update summary table rows
  document.querySelectorAll('#all-pairs-summary-tbody tr').forEach(row => {
    row.classList.toggle('active-row', row.dataset.symbol === symbol);
  });

  // 5. Reload charts and signal analysis
  loadPairData();
}
window.selectPair = selectPair;

// Helper to get crypto icon
function getCryptoIconHtml(symbol) {
  if (symbol.startsWith('BTC')) return '<span class="coin-icon-badge coin-btc"><i class="fa-brands fa-bitcoin"></i></span>';
  if (symbol.startsWith('ETH')) return '<span class="coin-icon-badge coin-eth"><i class="fa-brands fa-ethereum"></i></span>';
  if (symbol.startsWith('XRP')) return '<span class="coin-icon-badge coin-xrp"><i class="fa-solid fa-xmark"></i></span>';
  if (symbol.startsWith('BNB')) return '<span class="coin-icon-badge coin-bnb"><i class="fa-solid fa-coins"></i></span>';
  return '';
}

// Helper to get CFD icon
function getCfdIconHtml(symbol) {
  if (symbol === 'SILVER') return '<span class="coin-icon-badge coin-silver" style="background: rgba(148, 163, 184, 0.2); color: #cbd5e1;"><i class="fa-solid fa-gem"></i></span>';
  if (symbol === 'US500') return '<span class="coin-icon-badge coin-us500" style="background: rgba(16, 185, 129, 0.2); color: #34d399;"><i class="fa-solid fa-arrow-trend-up"></i></span>';
  if (symbol === 'US30') return '<span class="coin-icon-badge coin-us30" style="background: rgba(14, 165, 233, 0.2); color: #38bdf8;"><i class="fa-solid fa-city"></i></span>';
  if (symbol === 'BRENT') return '<span class="coin-icon-badge coin-brent" style="background: rgba(100, 116, 139, 0.2); color: #94a3b8;"><i class="fa-solid fa-oil-can"></i></span>';
  if (symbol === 'US100') return '<span class="coin-icon-badge coin-us100" style="background: rgba(99, 102, 241, 0.2); color: #818cf8;"><i class="fa-solid fa-chart-line"></i></span>';
  return '<span class="coin-icon-badge"><i class="fa-solid fa-gem text-emerald"></i></span>';
}

// 1. Fetch Market Summary (Top Ticker, Overview Board & Comparison Table)
async function fetchMarketSummary() {
  try {
    const res = await fetch(`/api/market-summary?category=${state.currentMarket}`);
    const data = await res.json();
    if (data.status !== 'success') return;

    const summaryList = data.summary || [];

    // Render 1: Top mini ticker tape (if present)
    const tickerContainer = document.getElementById('ticker-bar');
    if (tickerContainer) {
      tickerContainer.innerHTML = '';
      summaryList.forEach(item => {
        const el = document.createElement('div');
        el.className = `ticker-item ${item.symbol === state.currentSymbol ? 'active' : ''}`;
        el.dataset.symbol = item.symbol;
        
        const chgClass = item.change_pips >= 0 ? 'up' : 'down';
        const sign = item.change_pips >= 0 ? '+' : '';
        const unitSuffix = item.asset_type === 'crypto' ? ' USDT' : '';

        el.innerHTML = `
          <span class="ticker-sym">${item.symbol}</span>
          <span class="ticker-price font-mono">${item.price}${unitSuffix}</span>
          <span class="ticker-chg font-mono ${chgClass}">${sign}${item.change_pct}%</span>
        `;

        el.addEventListener('click', () => selectPair(item.symbol));
        tickerContainer.appendChild(el);
      });
    }

    // Render 2: All Pairs Status Overview Board Cards
    renderOverviewBoard(summaryList);

    // Render 3: All Pairs Status Quick Comparison Table (Right Sidebar)
    renderOverviewSummaryTable(summaryList);

    // Update banner for current pair
    const currentInfo = summaryList.find(s => s.symbol === state.currentSymbol);
    if (currentInfo) {
      updatePriceBanner(currentInfo);
    }

  } catch (err) {
    console.error('Error fetching market summary:', err);
  }
}

// Render Overview Board Cards
function renderOverviewBoard(summaryList) {
  const board = document.getElementById('all-pairs-board');
  if (!board) return;
  board.innerHTML = '';

  summaryList.forEach(item => {
    const card = document.createElement('div');
    const isActive = (item.symbol === state.currentSymbol);
    const isCrypto = (item.asset_type === 'crypto');
    const isCfd = (item.asset_type === 'cfd');
    const assetClass = isCrypto ? 'asset-crypto' : (isCfd ? 'asset-cfd' : 'asset-forex');
    card.className = `overview-card ${isActive ? 'active' : ''} ${assetClass}`;
    card.dataset.symbol = item.symbol;

    const chgClass = item.change_pips >= 0 ? 'text-success' : 'text-danger';
    const chgSign = item.change_pips >= 0 ? '+' : '';

    // Badge styling based on action
    let badgeClass = 'badge-neutral';
    let iconClass = 'fa-circle-pause';
    if (item.action === 'STRONG_BUY') {
      badgeClass = 'badge-strong-buy';
      iconClass = 'fa-circle-arrow-up';
    } else if (item.action === 'BUY') {
      badgeClass = 'badge-buy';
      iconClass = 'fa-arrow-trend-up';
    } else if (item.action === 'STRONG_SELL') {
      badgeClass = 'badge-strong-sell';
      iconClass = 'fa-circle-arrow-down';
    } else if (item.action === 'SELL') {
      badgeClass = 'badge-sell';
      iconClass = 'fa-arrow-trend-down';
    }

    const coinIcon = isCrypto ? getCryptoIconHtml(item.symbol) : (isCfd ? getCfdIconHtml(item.symbol) : '');
    let priceDisplay = item.price;
    if (isCrypto) {
      priceDisplay = `${item.price} <small class="text-muted text-xs">USDT</small>`;
    } else if (isCfd) {
      priceDisplay = `$${item.price}`;
    }

    const diffDisplay = (isCrypto || isCfd)
      ? `(${chgSign}${item.change_pct}%)` 
      : `${chgSign}${item.change_pips}p (${chgSign}${item.change_pct}%)`;

    card.innerHTML = `
      <div class="card-top-row">
        <div class="pair-id">
          <span class="pair-sym-txt">${coinIcon}${item.symbol}</span>
          <span class="pair-jpn-txt">${item.name}</span>
        </div>
        <div class="signal-badge ${badgeClass}" style="padding: 0.2rem 0.55rem; font-size: 0.72rem;">
          <i class="fa-solid ${iconClass}"></i>
          <span>${item.action_jp}</span>
        </div>
      </div>

      <div class="card-price-row">
        <span class="card-price-txt font-mono">${priceDisplay}</span>
        <span class="card-chg-txt font-mono ${chgClass}">${diffDisplay}</span>
      </div>

      <div class="card-bottom-meta">
        <div class="mini-score-bar" title="シグナル強度: ${item.confidence}%">
          <span class="text-xs">強度:</span>
          <div class="mini-bar-track">
            <div class="mini-bar-fill" style="width: ${item.confidence}%;"></div>
          </div>
          <span class="font-mono text-xs" style="font-weight: 600;">${item.confidence}%</span>
        </div>
        <span class="font-mono text-xs text-muted" title="MACD状態: ${item.macd_status || '中立'}"><i class="fa-solid fa-wave-square text-cyan"></i> ${item.macd_status ? item.macd_status.split('(')[0] : '中立'}</span>
        <span class="font-mono text-xs text-muted">RSI: ${item.rsi ? Number(item.rsi).toFixed(1) : '--'}</span>
      </div>
    `;

    card.addEventListener('click', () => selectPair(item.symbol));
    board.appendChild(card);
  });
}

// Render All Pairs Quick Summary Table in Right Sidebar
function renderOverviewSummaryTable(summaryList) {
  const tbody = document.getElementById('all-pairs-summary-tbody');
  if (!tbody) return;
  tbody.innerHTML = '';

  summaryList.forEach(item => {
    const tr = document.createElement('tr');
    const isActive = (item.symbol === state.currentSymbol);
    const isCrypto = (item.asset_type === 'crypto');
    const isCfd = (item.asset_type === 'cfd');
    tr.className = isActive ? 'active-row' : '';
    tr.dataset.symbol = item.symbol;

    let badgeClass = 'text-muted';
    let icon = 'fa-pause';
    if (item.action.includes('BUY')) {
      badgeClass = 'text-success';
      icon = 'fa-arrow-up';
    } else if (item.action.includes('SELL')) {
      badgeClass = 'text-danger';
      icon = 'fa-arrow-down';
    }

    const confColor = item.confidence >= 60 ? 'text-success' : (item.confidence >= 40 ? 'text-warning' : 'text-muted');

    let macdBadgeColor = 'text-muted';
    if (item.macd_status && (item.macd_status.includes('GC') || item.macd_status.includes('買い'))) {
      macdBadgeColor = 'text-success';
    } else if (item.macd_status && (item.macd_status.includes('DC') || item.macd_status.includes('売り'))) {
      macdBadgeColor = 'text-danger';
    }

    let assetBadge = '<span class="badge-asset-forex">FX</span>';
    if (isCrypto) {
      assetBadge = '<span class="badge-asset-crypto">Crypto</span>';
    } else if (isCfd) {
      assetBadge = '<span class="badge-asset-cfd">CFD</span>';
    }

    const coinIcon = isCrypto ? getCryptoIconHtml(item.symbol) : (isCfd ? getCfdIconHtml(item.symbol) : '');

    let displayPrice = item.price;
    if (isCfd) {
      displayPrice = `$${item.price}`;
    }

    tr.innerHTML = `
      <td>${assetBadge} <strong>${coinIcon}${item.symbol}</strong></td>
      <td class="font-mono">${displayPrice}</td>
      <td>
        <span class="${badgeClass}" style="font-weight: 700; font-size: 0.76rem;">
          <i class="fa-solid ${icon}"></i> ${item.action_jp}
        </span>
      </td>
      <td>
        <span class="font-mono text-xs ${macdBadgeColor}">
          ${item.macd_status || '中立'}
        </span>
      </td>
      <td>
        <span class="font-mono ${confColor}" style="font-weight: 600;">${item.confidence}%</span>
      </td>
      <td>
        <button class="btn-select-pair" onclick="selectPair('${item.symbol}')">
          ${isActive ? '選択中' : '表示'}
        </button>
      </td>
    `;

    tbody.appendChild(tr);
  });
}

// Update Top Price Banner
function updatePriceBanner(info) {
  document.getElementById('disp-pair').textContent = `${info.symbol} (${info.name})`;
  document.getElementById('disp-price').textContent = info.price;
  
  const changeEl = document.getElementById('disp-change');
  const chgSign = info.change_pips >= 0 ? '+' : '';
  changeEl.textContent = `${chgSign}${info.change_pips} pips (${chgSign}${info.change_pct}%)`;
  changeEl.className = `pair-change font-mono ${info.change_pips >= 0 ? 'up' : 'down'}`;
}

// 2. Fetch OHLCV & Indicators for Lightweight Charts
async function fetchOHLCVAndIndicators() {
  const url = `/api/ohlcv?symbol=${encodeURIComponent(state.currentSymbol)}&timeframe=${state.currentTimeframe}&limit=250`;
  const res = await fetch(url);
  const data = await res.json();

  if (data.status !== 'success') {
    throw new Error(data.message);
  }

  // Apply dynamic decimal precision based on currency pair & asset type
  let precision = 5;
  let minMove = 0.00001;
  if (state.currentSymbol.endsWith('/JPY')) {
    precision = 3;
    minMove = 0.001;
  } else if (['US100', 'US30'].includes(state.currentSymbol)) {
    precision = 1;
    minMove = 0.1;
  } else if (['US500', 'BRENT'].includes(state.currentSymbol)) {
    precision = 2;
    minMove = 0.01;
  } else if (state.currentSymbol === 'SILVER') {
    precision = 3;
    minMove = 0.001;
  } else if (['BTC/USDT', 'ETH/USDT'].includes(state.currentSymbol)) {
    precision = 2;
    minMove = 0.01;
  } else if (state.currentSymbol === 'XRP/USDT') {
    precision = 4;
    minMove = 0.0001;
  }
  const fmt = { priceFormat: { type: 'price', precision: precision, minMove: minMove } };

  state.charts.candleSeries.applyOptions(fmt);
  state.charts.ema20Series.applyOptions(fmt);
  state.charts.ema50Series.applyOptions(fmt);
  state.charts.ema200Series.applyOptions(fmt);
  state.charts.bbUpperSeries.applyOptions(fmt);
  state.charts.bbLowerSeries.applyOptions(fmt);

  // Update Main Chart
  state.charts.candleSeries.setData(data.candles);
  state.charts.ema20Series.setData(data.ema20);
  state.charts.ema50Series.setData(data.ema50);
  state.charts.ema200Series.setData(data.ema200);
  state.charts.bbUpperSeries.setData(data.bb_upper);
  state.charts.bbLowerSeries.setData(data.bb_lower);

  // Update Sub-Charts
  state.charts.macdLine.setData(data.macd);
  state.charts.macdSignal.setData(data.macd_signal);
  state.charts.macdHist.setData(data.macd_hist);
  state.charts.rsiLine.setData(data.rsi);

  // Display latest MACD & RSI values
  if (data.macd.length > 0) {
    const lastM = data.macd[data.macd.length - 1].value;
    const lastS = data.macd_signal[data.macd_signal.length - 1].value;
    document.getElementById('disp-macd-val').textContent = `MACD: ${lastM.toFixed(3)} | Signal: ${lastS.toFixed(3)}`;
  }
  if (data.rsi.length > 0) {
    const lastR = data.rsi[data.rsi.length - 1].value;
    document.getElementById('disp-rsi-val').textContent = `RSI: ${lastR.toFixed(1)}`;
  }

  // Auto-fit content nicely
  state.charts.main.timeScale().fitContent();
  state.charts.macd.timeScale().fitContent();
  state.charts.rsi.timeScale().fitContent();
}

// 3. Fetch Signal Analysis & Domestic FX Manual Order Guide
async function fetchSignal() {
  const url = `/api/signal?symbol=${encodeURIComponent(state.currentSymbol)}&timeframe=${state.currentTimeframe}&risk_pct=${state.riskPct}`;
  const res = await fetch(url);
  const json = await res.json();

  if (json.status !== 'success') return;
  const sig = json.data;
  state.lastSignalData = sig;

  // Title in card
  const titleEl = document.getElementById('current-pair-signal-title');
  if (titleEl) titleEl.textContent = `${sig.symbol} (${sig.name})`;

  // Signal Badge & Score
  const badge = document.getElementById('badge-signal');
  const badgeText = document.getElementById('badge-signal-text');
  badgeText.textContent = sig.action_jp;

  badge.className = 'signal-badge';
  if (sig.action === 'STRONG_BUY') badge.classList.add('badge-strong-buy');
  else if (sig.action === 'BUY') badge.classList.add('badge-buy');
  else if (sig.action === 'STRONG_SELL') badge.classList.add('badge-strong-sell');
  else if (sig.action === 'SELL') badge.classList.add('badge-sell');
  else badge.classList.add('badge-neutral');

  // Confidence Meter
  const fill = document.getElementById('conf-meter-fill');
  const label = document.getElementById('conf-meter-label');
  fill.style.width = `${sig.confidence}%`;
  label.textContent = `シグナル強度: ${sig.confidence}%`;

  // Reasons Checklist
  const reasonsList = document.getElementById('signal-reasons-list');
  reasonsList.innerHTML = '';
  if (sig.reasons && sig.reasons.length > 0) {
    sig.reasons.forEach(r => {
      const item = document.createElement('div');
      item.className = 'reason-item';
      item.innerHTML = `<i class="fa-solid fa-check"></i> <span>${r}</span>`;
      reasonsList.appendChild(item);
    });
  } else {
    reasonsList.innerHTML = '<div class="reason-item"><span>分析中...</span></div>';
  }

  // Update Manual Order Guide (adapt for Forex vs Crypto vs CFD)
  const plan = sig.trade_plan;
  const isCrypto = (sig.asset_type === 'crypto');
  const isCfd = (sig.asset_type === 'cfd');

  const guideTitleEl = document.getElementById('guide-box-title');
  const guideSubtitleEl = document.getElementById('guide-box-subtitle');
  const guideUnitsLabelEl = document.getElementById('guide-units-label');
  const guideMarginLabelEl = document.getElementById('guide-margin-label');
  const btnCopyLabelEl = document.getElementById('btn-copy-label');

  if (isCfd) {
    if (guideTitleEl) guideTitleEl.innerHTML = '<i class="fa-solid fa-gem text-emerald"></i> 国内CFD 手動発注ガイド（推奨値）';
    if (guideSubtitleEl) guideSubtitleEl.textContent = `資金10万円・許容損失1.5%・レバレッジ${plan.leverage}倍（国内店頭CFD基準）計算`;
    if (guideUnitsLabelEl) guideUnitsLabelEl.textContent = `推奨注文数量 (${plan.unit_name || '枚'})`;
    if (guideMarginLabelEl) guideMarginLabelEl.textContent = `必要証拠金目安 (レバ${plan.leverage}倍)`;
    if (btnCopyLabelEl) btnCopyLabelEl.textContent = '国内CFD 発注メモをコピー';
  } else if (isCrypto) {
    if (guideTitleEl) guideTitleEl.innerHTML = '<i class="fa-brands fa-bitcoin text-amber"></i> 暗号資産 手動発注ガイド（取引所対応）';
    if (guideSubtitleEl) guideSubtitleEl.textContent = `資金10万円・許容損失1.5%・レバレッジ${plan.leverage}倍（現物/レバレッジ）計算`;
    if (guideUnitsLabelEl) guideUnitsLabelEl.textContent = `推奨注文数量 (${plan.unit_name || 'Token'})`;
    if (guideMarginLabelEl) guideMarginLabelEl.textContent = `必要証拠金目安 (レバ${plan.leverage}倍)`;
    if (btnCopyLabelEl) btnCopyLabelEl.textContent = '暗号資産 発注メモをコピー';
  } else {
    if (guideTitleEl) guideTitleEl.innerHTML = '<i class="fa-solid fa-pen-to-square"></i> 国内FX 手動発注ガイド（推奨値）';
    if (guideSubtitleEl) guideSubtitleEl.textContent = '資金10万円・許容損失1.5%・レバレッジ25倍計算';
    if (guideUnitsLabelEl) guideUnitsLabelEl.textContent = '推奨通貨量 (ロット)';
    if (guideMarginLabelEl) guideMarginLabelEl.textContent = '必要証拠金目安 (余力使用率)';
    if (btnCopyLabelEl) btnCopyLabelEl.textContent = '発注情報をコピー';
  }

  if (plan) {
    document.getElementById('guide-action').textContent = sig.action.includes('BUY') ? '買い (LONG)' : (sig.action.includes('SELL') ? '売り (SHORT)' : '待機 (NEUTRAL)');
    document.getElementById('guide-action').className = `guide-val font-mono ${sig.action.includes('BUY') ? 'text-success' : (sig.action.includes('SELL') ? 'text-danger' : 'text-muted')}`;

    let defaultUnitStr = `${plan.recommended_units.toLocaleString()} 通貨 (${plan.recommended_lots} Lot)`;
    if (isCrypto) defaultUnitStr = `${plan.recommended_units} ${plan.unit_name}`;
    else if (isCfd) defaultUnitStr = `${plan.recommended_units} ${plan.unit_name || '枚'}`;

    document.getElementById('guide-units').textContent = plan.units_display || defaultUnitStr;
    
    let entryText = plan.entry_price;
    if (isCrypto) entryText = `${plan.entry_price} USDT`;
    else if (isCfd) entryText = `$${plan.entry_price}`;
    document.getElementById('guide-entry').textContent = entryText;

    let diffUnit = 'pips';
    if (isCrypto) diffUnit = 'USDT';
    else if (isCfd) diffUnit = '$';
    const slDist = plan.sl_distance_display || `${plan.sl_pips} ${diffUnit}`;
    const tpDist = plan.tp_distance_display || `${plan.tp_pips} ${diffUnit}`;

    document.getElementById('guide-sl').textContent = `${plan.stop_loss} (${slDist})`;
    document.getElementById('guide-tp').textContent = `${plan.take_profit} (${tpDist})`;
    document.getElementById('guide-rr').textContent = plan.risk_reward_ratio;
    document.getElementById('guide-loss').textContent = `-¥${plan.estimated_loss_jpy.toLocaleString()}`;
    document.getElementById('guide-profit').textContent = `+¥${plan.estimated_profit_jpy.toLocaleString()}`;
    document.getElementById('guide-margin').textContent = `¥${plan.required_margin_jpy.toLocaleString()} (${plan.margin_usage_pct}%) / 実効レバ ${plan.effective_leverage}倍`;
  }

  // Update RSI header with 1H and 4H RSI status
  if (sig.indicators) {
    const rsi1h = sig.indicators.rsi;
    const rsi4h = sig.indicators.rsi_4h;
    const rsiEl = document.getElementById('disp-rsi-val');
    if (rsiEl) {
      if (rsi4h !== undefined && rsi4h !== null) {
        const badgeColor = rsi4h <= 30 ? 'text-danger fw-bold' : (rsi4h >= 70 ? 'text-warning fw-bold' : 'text-success');
        rsiEl.innerHTML = `RSI: ${Number(rsi1h).toFixed(1)} <span class="text-muted" style="font-size:0.75rem;">(4H: <span class="${badgeColor}">${Number(rsi4h).toFixed(1)}</span>)</span>`;
      } else {
        rsiEl.textContent = `RSI: ${Number(rsi1h).toFixed(1)}`;
      }
    }
  }
}

// 4. Fetch Virtual Paper Trading Portfolio
async function fetchPortfolio() {
  try {
    const res = await fetch('/api/portfolio');
    const json = await res.json();
    if (json.status !== 'success') return;
    const p = json.data;
    state.cachedPortfolio = p;

    // Account Summary
    document.getElementById('port-balance').textContent = `¥${Math.round(p.balance).toLocaleString()}`;
    document.getElementById('port-equity').textContent = `¥${Math.round(p.equity).toLocaleString()}`;
    
    const unEl = document.getElementById('port-unrealized');
    const sign = p.unrealized_pnl >= 0 ? '+' : '';
    unEl.textContent = `${sign}¥${p.unrealized_pnl.toLocaleString()}`;
    unEl.className = `bal-val font-mono ${p.unrealized_pnl >= 0 ? 'text-success' : 'text-danger'}`;

    const lev = p.margin_level_pct > 9000 ? '無制限' : `${p.margin_level_pct.toFixed(1)}%`;
    document.getElementById('port-margin-level').textContent = lev;

    // Render Filtered Positions
    renderFilteredPositions();

    // Trade History Table & Stats
    if (p.stats) {
      document.getElementById('hist-winrate').textContent = `${p.stats.win_rate}% (${p.stats.total_trades}戦)`;
      const netSign = p.stats.net_profit_jpy >= 0 ? '+' : '';
      const netEl = document.getElementById('hist-total-pnl');
      netEl.textContent = `${netSign}¥${p.stats.net_profit_jpy.toLocaleString()}`;
      netEl.className = `font-mono ${p.stats.net_profit_jpy >= 0 ? 'text-success' : 'text-danger'}`;
    }

    const hBody = document.getElementById('history-tbody');
    hBody.innerHTML = '';
    if (!p.history || p.history.length === 0) {
      hBody.innerHTML = '<tr><td colspan="7" class="text-center text-muted">履歴はありません</td></tr>';
    } else {
      p.history.slice(0, 10).forEach(h => {
        const tr = document.createElement('tr');
        const pnlClass = h.pnl_jpy >= 0 ? 'text-success' : 'text-danger';
        const pnlSign = h.pnl_jpy >= 0 ? '+' : '';
        const sideBadge = h.side === 'BUY' ? '<span class="text-success">買い</span>' : '<span class="text-danger">売り</span>';
        const isCrypto = (h.asset_type === 'crypto' || getAssetType(h.symbol) === 'crypto');
        const isCfd = (h.asset_type === 'cfd' || getAssetType(h.symbol) === 'cfd');
        let assetBadge = '<span class="badge-asset-forex">FX</span>';
        if (isCrypto) {
          assetBadge = '<span class="badge-asset-crypto">Crypto</span>';
        } else if (isCfd) {
          assetBadge = '<span class="badge-asset-cfd">CFD</span>';
        }

        tr.innerHTML = `
          <td class="text-muted">${h.exit_time.substring(5, 16)}</td>
          <td>${assetBadge}</td>
          <td><strong>${h.symbol}</strong></td>
          <td>${sideBadge}</td>
          <td class="font-mono text-xs">${h.lots_display || h.units}</td>
          <td class="font-mono ${pnlClass}"><strong>${pnlSign}¥${h.pnl_jpy.toLocaleString()}</strong></td>
          <td class="text-muted">${h.reason}</td>
        `;
        hBody.appendChild(tr);
      });
    }

  } catch (err) {
    console.error('Error fetching portfolio:', err);
  }
}

// Render Filtered Positions in Paper Portfolio
function renderFilteredPositions() {
  if (!state.cachedPortfolio) return;
  const p = state.cachedPortfolio;
  const filter = state.posFilter;

  const allPositions = p.positions || [];
  const forexPositions = allPositions.filter(pos => pos.asset_type === 'forex' || getAssetType(pos.symbol) === 'forex');
  const cryptoPositions = allPositions.filter(pos => pos.asset_type === 'crypto' || getAssetType(pos.symbol) === 'crypto');
  const cfdPositions = allPositions.filter(pos => pos.asset_type === 'cfd' || getAssetType(pos.symbol) === 'cfd');

  // Update counts on filter chips
  const countAll = document.getElementById('filter-count-all');
  const countForex = document.getElementById('filter-count-forex');
  const countCrypto = document.getElementById('filter-count-crypto');
  const countCfd = document.getElementById('filter-count-cfd');
  if (countAll) countAll.textContent = allPositions.length;
  if (countForex) countForex.textContent = forexPositions.length;
  if (countCrypto) countCrypto.textContent = cryptoPositions.length;
  if (countCfd) countCfd.textContent = cfdPositions.length;

  // Filter positions
  let filtered = allPositions;
  if (filter === 'forex') filtered = forexPositions;
  else if (filter === 'crypto') filtered = cryptoPositions;
  else if (filter === 'cfd') filtered = cfdPositions;

  // Open Positions Count Badge
  document.getElementById('open-pos-count').textContent = allPositions.length;
  const pBody = document.getElementById('positions-tbody');
  pBody.innerHTML = '';

  if (filtered.length === 0) {
    let emptyMsg = '保有中のポジションはありません';
    if (filter === 'crypto') emptyMsg = '暗号資産のポジションはありません';
    else if (filter === 'cfd') emptyMsg = 'CFDのポジションはありません';
    else if (filter === 'forex') emptyMsg = 'FXのポジションはありません';
    pBody.innerHTML = `<tr><td colspan="8" class="text-center text-muted">${emptyMsg}</td></tr>`;
  } else {
    filtered.forEach(pos => {
      const tr = document.createElement('tr');
      const pnlClass = pos.unrealized_pnl_jpy >= 0 ? 'text-success' : 'text-danger';
      const pnlSign = pos.unrealized_pnl_jpy >= 0 ? '+' : '';
      const sideBadge = pos.side === 'BUY' ? '<span class="text-success">買い</span>' : '<span class="text-danger">売り</span>';
      const isCrypto = (pos.asset_type === 'crypto' || getAssetType(pos.symbol) === 'crypto');
      const isCfd = (pos.asset_type === 'cfd' || getAssetType(pos.symbol) === 'cfd');
      let assetBadge = '<span class="badge-asset-forex">FX</span>';
      if (isCrypto) {
        assetBadge = '<span class="badge-asset-crypto">Crypto</span>';
      } else if (isCfd) {
        assetBadge = '<span class="badge-asset-cfd">CFD</span>';
      }

      let defaultUnit = `${pos.units.toLocaleString()} (${pos.lots} Lot)`;
      if (isCrypto) defaultUnit = `${pos.units} Token`;
      else if (isCfd) defaultUnit = `${pos.units} ${pos.unit_name || '枚'}`;

      const unitText = pos.units_display || defaultUnit;

      tr.innerHTML = `
        <td>${assetBadge}</td>
        <td><strong>${pos.symbol}</strong></td>
        <td>${sideBadge}</td>
        <td class="font-mono text-xs">${unitText}</td>
        <td class="font-mono">${pos.entry_price}</td>
        <td class="font-mono">${pos.current_price}</td>
        <td class="font-mono ${pnlClass}"><strong>${pnlSign}¥${pos.unrealized_pnl_jpy.toLocaleString()}</strong> (${pnlSign}${pos.pnl_pct}%)</td>
        <td>
          <button class="btn-close-pos" onclick="closePaperPosition('${pos.id}', ${pos.current_price})">
            決済
          </button>
        </td>
      `;
      pBody.appendChild(tr);
    });
  }
}

// Copy Manual Order Guide to Clipboard
function copyOrderToClipboard() {
  if (!state.lastSignalData || !state.lastSignalData.trade_plan) {
    showToastMessage('発注データがありません', 'error');
    return;
  }

  const sig = state.lastSignalData;
  const p = sig.trade_plan;
  const isCrypto = (sig.asset_type === 'crypto');
  const isCfd = (sig.asset_type === 'cfd');

  let text = '';
  if (isCfd) {
    const diffUnit = '$';
    text = `【国内CFD 手動発注メモ】
銘柄: ${sig.symbol} (${sig.name})
売買区分: ${sig.action.includes('BUY') ? '買い (LONG / 新規買付)' : (sig.action.includes('SELL') ? '売り (SHORT / 新規売建)' : '様子見')}
推奨取引数量: ${p.units_display || (p.recommended_units + ' ' + (p.unit_name || '枚'))}
現在レート/目安: $${p.entry_price}
損切り (逆指値/SL): ${p.stop_loss} (-${p.sl_distance_display || (p.sl_pips + ' ' + diffUnit)} / 想定損失 -¥${p.estimated_loss_jpy.toLocaleString()})
利確 (指値/TP): ${p.take_profit} (+${p.tp_distance_display || (p.tp_pips + ' ' + diffUnit)} / 想定利益 +¥${p.estimated_profit_jpy.toLocaleString()})
リスクリワード比: ${p.risk_reward_ratio || '1 : 1.8'}
必要証拠金目安: 約 ¥${p.required_margin_jpy.toLocaleString()} (レバレッジ${p.leverage}倍)
シグナル強度: ${sig.confidence}%`;
  } else if (isCrypto) {
    text = `【暗号資産 (Crypto) 取引所発注メモ】
銘柄: ${sig.symbol} (${sig.name})
売買区分: ${sig.action.includes('BUY') ? '買い (LONG / 新規買付)' : (sig.action.includes('SELL') ? '売り (SHORT / 空売り)' : '様子見')}
注文数量: ${p.units_display || (p.recommended_units + ' ' + (p.unit_name || ''))}
現在値/エントリー目安: ${p.entry_price} USDT
損切り (Stop Loss): ${p.stop_loss} USDT (-${p.sl_distance_display || (p.sl_pips + ' pips')} / 想定損失 約-¥${p.estimated_loss_jpy.toLocaleString()})
目標利確 (Take Profit): ${p.take_profit} USDT (+${p.tp_distance_display || (p.tp_pips + ' pips')} / 想定利益 約+¥${p.estimated_profit_jpy.toLocaleString()})
リスクリワード比: ${p.risk_reward_ratio || '1 : 1.5'}
必要証拠金目安: 約 ¥${p.required_margin_jpy.toLocaleString()} (レバレッジ${p.leverage}倍計算)
シグナル強度: ${sig.confidence}%`;
  } else {
    text = `【国内FX 手動発注メモ】
銘柄: ${sig.symbol} (${sig.name})
売買: ${sig.action.includes('BUY') ? '買い (新規成行/指値)' : '売り (新規成行/指値)'}
数量: ${p.recommended_units.toLocaleString()} 通貨 (${p.recommended_lots} Lot)
指値/現在値: ${p.entry_price}
損切り (逆指値/SL): ${p.stop_loss} (-${p.sl_pips} pips / 想定損失 -¥${p.estimated_loss_jpy.toLocaleString()})
利確 (指値/TP): ${p.take_profit} (+${p.tp_pips} pips / 想定利益 +¥${p.estimated_profit_jpy.toLocaleString()})
リスクリワード: ${p.risk_reward_ratio || '1 : 1.5'}
シグナル強度: ${sig.confidence}%`;
  }

  navigator.clipboard.writeText(text).then(() => {
    let msg = '国内FX用の発注パラメータをコピーしました！';
    if (isCfd) msg = '国内CFD用の発注パラメータをコピーしました！';
    else if (isCrypto) msg = '暗号資産用の発注パラメータをコピーしました！';
    showToastMessage(msg, 'success');
  }).catch(() => {
    showToastMessage('コピーに失敗しました', 'error');
  });
}

// Quick Paper Trade Order
async function placeQuickPaperOrder() {
  if (!state.lastSignalData || !state.lastSignalData.trade_plan) {
    showToastMessage('シグナルが取得できていません', 'error');
    return;
  }

  const sig = state.lastSignalData;
  const p = sig.trade_plan;

  let side = 'BUY';
  if (sig.action.includes('SELL')) side = 'SELL';
  else if (sig.action === 'NEUTRAL') {
    const confirmNeutral = confirm('現在は「様子見（中立）」と判定されていますが、テスト発注しますか？');
    if (!confirmNeutral) return;
  }

  try {
    const res = await fetch('/api/portfolio/order', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        symbol: sig.symbol,
        side: side,
        entry_price: p.entry_price,
        units: p.recommended_units,
        stop_loss: p.stop_loss,
        take_profit: p.take_profit,
        note: `${sig.action_jp} シグナル発注`
      })
    });

    const json = await res.json();
    if (json.status === 'success') {
      const unitText = p.units_display || `${p.recommended_units}`;
      showToastMessage(`${sig.symbol} の仮想ポジション（${unitText}）を発注しました！`, 'success');
      // Switch to portfolio tab
      document.querySelector('[data-tab="tab-paper"]').click();
      fetchPortfolio();
    } else {
      showToastMessage(json.message || '発注に失敗しました', 'error');
    }
  } catch (err) {
    console.error('Order error:', err);
    showToastMessage('発注処理中にエラーが発生しました', 'error');
  }
}

// Close Paper Position
window.closePaperPosition = async function(posId, currentPrice) {
  if (!confirm('このポジションを手動決済しますか？')) return;

  try {
    const res = await fetch('/api/portfolio/close', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        pos_id: posId,
        exit_price: currentPrice
      })
    });

    const json = await res.json();
    if (json.status === 'success') {
      const pnl = json.record.pnl_jpy;
      const sign = pnl >= 0 ? '+' : '';
      showToastMessage(`ポジションを決済しました（損益: ${sign}¥${pnl}）`, pnl >= 0 ? 'success' : 'error');
      fetchPortfolio();
    } else {
      showToastMessage(json.message || '決済に失敗しました', 'error');
    }
  } catch (err) {
    console.error('Close error:', err);
  }
};

// Reset Paper Account
async function resetPaperAccount() {
  if (!confirm('仮想口座を初期状態（100,000円）にリセットしますか？取引履歴も消去されます。')) return;

  try {
    const res = await fetch('/api/portfolio/reset', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ balance: 100000.0 })
    });
    const json = await res.json();
    if (json.status === 'success') {
      showToastMessage('口座を初期残高 100,000円 にリセットしました', 'success');
      fetchPortfolio();
    }
  } catch (err) {
    console.error(err);
  }
}

// Run Historical Backtest
async function runBacktestSimulation() {
  const btn = document.getElementById('btn-run-backtest');
  const originalText = btn.innerHTML;
  btn.innerHTML = '<i class="fa-solid fa-circle-notch fa-spin"></i> 検証中...';
  btn.disabled = true;

  const symbol = document.getElementById('bt-symbol').value;
  const timeframe = document.getElementById('bt-timeframe').value;
  const risk = parseFloat(document.getElementById('bt-risk').value);
  const lookbackEl = document.getElementById('bt-lookback');
  const lookback = lookbackEl ? parseInt(lookbackEl.value) : 700;
  const adxEl = document.getElementById('bt-adx');
  const adxVal = adxEl ? adxEl.value : 'auto';

  try {
    const res = await fetch('/api/backtest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        symbol: symbol,
        timeframe: timeframe,
        risk_pct: risk,
        initial_balance: 100000.0,
        lookback: lookback,
        adx_threshold: adxVal
      })
    });

    const json = await res.json();
    if (json.status === 'success') {
      renderBacktestResults(json.data);
      showToastMessage('バックテスト検証が完了しました！', 'success');
    } else {
      showToastMessage(json.message || 'バックテストに失敗しました', 'error');
    }
  } catch (err) {
    console.error('Backtest error:', err);
    showToastMessage('検証処理中にエラーが発生しました', 'error');
  } finally {
    btn.innerHTML = originalText;
    btn.disabled = false;
  }
}

function renderBacktestResults(data) {
  const box = document.getElementById('bt-results-box');
  box.style.display = 'block';

  document.getElementById('bt-final-balance').textContent = `¥${data.final_balance.toLocaleString()}`;
  
  const netSign = data.net_pnl >= 0 ? '+' : '';
  const netEl = document.getElementById('bt-net-pnl');
  netEl.textContent = `${netSign}¥${data.net_pnl.toLocaleString()} (${netSign}${data.roi_pct}%)`;
  netEl.className = `res-val font-mono ${data.net_pnl >= 0 ? 'text-success' : 'text-danger'}`;

  document.getElementById('bt-total-trades').textContent = `${data.total_trades} 回 (勝: ${data.win_count} / 負: ${data.loss_count})`;
  document.getElementById('bt-win-rate').textContent = `${data.win_rate}%`;
  document.getElementById('bt-pf').textContent = data.profit_factor;
  document.getElementById('bt-max-dd').textContent = `${data.max_drawdown_pct}%`;

  // Render per-pair breakdown if ALL pairs tested
  const breakdownBox = document.getElementById('bt-breakdown-box');
  const breakdownTbody = document.getElementById('bt-breakdown-tbody');
  if (breakdownBox && breakdownTbody) {
    if (data.is_all && data.pair_breakdown) {
      breakdownBox.style.display = 'block';
      breakdownTbody.innerHTML = '';
      for (const [sym, p] of Object.entries(data.pair_breakdown)) {
        const tr = document.createElement('tr');
        const pnlSign = p.net_pnl >= 0 ? '+' : '';
        const pnlClass = p.net_pnl >= 0 ? 'text-success' : 'text-danger';
        tr.innerHTML = `
          <td><strong>${sym}</strong></td>
          <td class="font-mono ${pnlClass}"><strong>${pnlSign}¥${p.net_pnl.toLocaleString()}</strong></td>
          <td class="font-mono">${p.total_trades}戦 ${p.win_count}勝${p.loss_count}敗 (${p.win_rate}%)</td>
          <td class="font-mono">${p.profit_factor}</td>
        `;
        breakdownTbody.appendChild(tr);
      }
    } else {
      breakdownBox.style.display = 'none';
    }
  }

  // Render recent trades table
  const tbody = document.getElementById('bt-trades-tbody');
  tbody.innerHTML = '';

  if (data.trades.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted">該当期間にエントリー条件を満たした取引はありませんでした（厳格な低リスクフィルターによる見送り）</td></tr>';
  } else {
    data.trades.slice(-8).reverse().forEach(t => {
      const tr = document.createElement('tr');
      const pnlClass = t.pnl_jpy >= 0 ? 'text-success' : 'text-danger';
      const pnlSign = t.pnl_jpy >= 0 ? '+' : '';
      const symPrefix = t.symbol ? `<span class="badge-neutral" style="font-size:0.7rem; padding: 2px 4px; margin-right:4px;">${t.symbol}</span>` : '';
      const sideBadge = t.type === 'BUY' ? '<span class="text-success">買</span>' : '<span class="text-danger">売</span>';

      tr.innerHTML = `
        <td>${symPrefix}${sideBadge}</td>
        <td class="font-mono">${t.entry_price}</td>
        <td class="font-mono">${t.exit_price}</td>
        <td class="font-mono ${pnlClass}"><strong>${pnlSign}¥${t.pnl_jpy}</strong></td>
        <td class="text-muted text-sm">${t.exit_reason.split(' ')[0]}</td>
      `;
      tbody.appendChild(tr);
    });
  }
}

// Toast System
function showToastMessage(msg, type = 'info') {
  const container = document.getElementById('toast-container');
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;

  const icon = type === 'success' ? 'fa-circle-check' : (type === 'error' ? 'fa-triangle-exclamation' : 'fa-info-circle');
  toast.innerHTML = `<i class="fa-solid ${icon}"></i> <span>${msg}</span>`;

  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(10px)';
    toast.style.transition = 'all 0.3s ease';
    setTimeout(() => toast.remove(), 300);
  }, 3500);
}

// ==========================================================================
// Notification Settings Modal Logic
// ==========================================================================
function setupNotificationModal() {
  const modal = document.getElementById('notify-modal');
  const openBtn = document.getElementById('btn-open-notify-modal');
  const closeBtn = document.getElementById('btn-close-notify-modal');
  const saveBtn = document.getElementById('btn-save-notification-cfg');
  const testBtn = document.getElementById('btn-test-notification');

  // Open & Close
  openBtn.addEventListener('click', () => {
    fetchNotificationConfig();
    modal.classList.add('open');
  });

  closeBtn.addEventListener('click', () => {
    modal.classList.remove('open');
  });

  modal.addEventListener('click', (e) => {
    if (e.target === modal) modal.classList.remove('open');
  });

  // Channel Selection Cards
  document.querySelectorAll('.channel-card').forEach(card => {
    card.addEventListener('click', () => {
      document.querySelectorAll('.channel-card').forEach(c => c.classList.remove('active'));
      card.classList.add('active');
      const channel = card.dataset.channel;
      card.querySelector('input[type="radio"]').checked = true;

      // Show/hide relevant settings boxes
      document.getElementById('settings-line-bot').style.display = channel === 'line_bot' ? 'block' : 'none';
      document.getElementById('settings-discord').style.display = channel === 'discord' ? 'block' : 'none';
      document.getElementById('settings-line-notify').style.display = channel === 'line_notify' ? 'block' : 'none';
    });
  });

  // Save Settings
  saveBtn.addEventListener('click', saveNotificationConfig);

  // Test Notification
  testBtn.addEventListener('click', sendTestNotification);
}

async function fetchNotificationConfig() {
  try {
    const res = await fetch('/api/notifications/config');
    const data = await res.json();
    if (data.status !== 'success') return;
    const cfg = data.config;

    // Update Nav indicator
    const indicator = document.getElementById('nav-notify-indicator');
    if (indicator) {
      indicator.classList.toggle('active', !!cfg.enabled);
    }

    // Populate modal inputs
    document.getElementById('cfg-notify-enabled').checked = !!cfg.enabled;
    document.getElementById('cfg-line-token').value = cfg.line_bot_token || '';
    document.getElementById('cfg-line-uid').value = cfg.line_bot_user_id || '';
    document.getElementById('cfg-discord-url').value = cfg.discord_webhook_url || '';
    document.getElementById('cfg-line-notify-token').value = cfg.line_notify_token || '';

    document.getElementById('cfg-trigger-buy').checked = cfg.notify_on_buy !== false;
    document.getElementById('cfg-trigger-sell').checked = cfg.notify_on_sell !== false;
    document.getElementById('cfg-trigger-close').checked = cfg.notify_on_trade_closed !== false;
    const earlyExitEl = document.getElementById('cfg-trigger-early-exit');
    if (earlyExitEl) earlyExitEl.checked = cfg.notify_on_early_exit !== false;

    if (cfg.min_confidence) document.getElementById('cfg-min-conf').value = cfg.min_confidence;
    if (cfg.check_interval_minutes) document.getElementById('cfg-interval').value = cfg.check_interval_minutes;

    // Activate correct channel card
    const targetChannel = cfg.channel || 'line_bot';
    document.querySelectorAll('.channel-card').forEach(card => {
      const isTarget = (card.dataset.channel === targetChannel);
      card.classList.toggle('active', isTarget);
      if (isTarget) {
        card.querySelector('input[type="radio"]').checked = true;
      }
    });

    document.getElementById('settings-line-bot').style.display = targetChannel === 'line_bot' ? 'block' : 'none';
    document.getElementById('settings-discord').style.display = targetChannel === 'discord' ? 'block' : 'none';
    document.getElementById('settings-line-notify').style.display = targetChannel === 'line_notify' ? 'block' : 'none';

  } catch (err) {
    console.error('Failed to fetch notification config:', err);
  }
}

async function saveNotificationConfig() {
  const saveBtn = document.getElementById('btn-save-notification-cfg');
  const origText = saveBtn.innerHTML;
  saveBtn.innerHTML = '<i class="fa-solid fa-circle-notch fa-spin"></i> 保存中...';
  saveBtn.disabled = true;

  const activeChannelCard = document.querySelector('.channel-card.active');
  const channel = activeChannelCard ? activeChannelCard.dataset.channel : 'line_bot';

  const payload = {
    enabled: document.getElementById('cfg-notify-enabled').checked,
    channel: channel,
    line_bot_token: document.getElementById('cfg-line-token').value.trim(),
    line_bot_user_id: document.getElementById('cfg-line-uid').value.trim(),
    discord_webhook_url: document.getElementById('cfg-discord-url').value.trim(),
    line_notify_token: document.getElementById('cfg-line-notify-token').value.trim(),
    notify_on_strong_buy: document.getElementById('cfg-trigger-buy').checked,
    notify_on_buy: document.getElementById('cfg-trigger-buy').checked,
    notify_on_strong_sell: document.getElementById('cfg-trigger-sell').checked,
    notify_on_sell: document.getElementById('cfg-trigger-sell').checked,
    notify_on_trade_closed: document.getElementById('cfg-trigger-close').checked,
    notify_on_early_exit: document.getElementById('cfg-trigger-early-exit') ? document.getElementById('cfg-trigger-early-exit').checked : true,
    min_confidence: parseInt(document.getElementById('cfg-min-conf').value),
    check_interval_minutes: parseInt(document.getElementById('cfg-interval').value)
  };

  try {
    const res = await fetch('/api/notifications/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const json = await res.json();
    if (json.status === 'success') {
      showToastMessage('通知設定を保存しました！', 'success');
      document.getElementById('nav-notify-indicator').classList.toggle('active', payload.enabled);
      document.getElementById('notify-modal').classList.remove('open');
    } else {
      showToastMessage(json.message || '保存に失敗しました', 'error');
    }
  } catch (err) {
    console.error(err);
    showToastMessage('設定保存中にエラーが発生しました', 'error');
  } finally {
    saveBtn.innerHTML = origText;
    saveBtn.disabled = false;
  }
}

async function sendTestNotification() {
  const testBtn = document.getElementById('btn-test-notification');
  const origText = testBtn.innerHTML;
  testBtn.innerHTML = '<i class="fa-solid fa-circle-notch fa-spin"></i> 送信中...';
  testBtn.disabled = true;

  const activeChannelCard = document.querySelector('.channel-card.active');
  const channel = activeChannelCard ? activeChannelCard.dataset.channel : 'line_bot';

  const payload = {
    channel: channel,
    line_bot_token: document.getElementById('cfg-line-token').value.trim(),
    line_bot_user_id: document.getElementById('cfg-line-uid').value.trim(),
    discord_webhook_url: document.getElementById('cfg-discord-url').value.trim(),
    line_notify_token: document.getElementById('cfg-line-notify-token').value.trim()
  };

  try {
    const res = await fetch('/api/notifications/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const json = await res.json();
    if (json.status === 'success') {
      showToastMessage(json.message || 'テスト通知を送信しました！スマホをご確認ください', 'success');
    } else {
      showToastMessage(json.message || 'テスト送信に失敗しました。設定値をご確認ください', 'error');
    }
  } catch (err) {
    console.error(err);
    showToastMessage('テスト送信処理中にエラーが発生しました', 'error');
  } finally {
    testBtn.innerHTML = origText;
    testBtn.disabled = false;
  }
}
