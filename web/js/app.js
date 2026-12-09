import { AnalysisClient } from './analysis-client.js';
import {
  $, element, showAlert, showRuntime, renderIssues, renderProducts, renderStageOptions,
  renderAlarms, chartCard,
} from './views.js';

const MAX_FILE_BYTES = 5 * 1024 * 1024;
const PLOTLY_URL = 'https://cdn.plot.ly/plotly-4.1.1.min.js';
const PLOTLY_TIMEOUT_MS = 90_000;
// 처음 열었을 때 보여 줄 예시 데이터 (web/sample 폴더). 다른 CSV를 올리면 그 파일로 바뀝니다.
const EXAMPLE = { file: 'vitaminC_1000mg_data.csv', product: '비타민 C 1000mg', stage: '반제품' };

// 화면 상태는 여기서 관리하고, 표·카드 생성은 views.js, 계산과 그래프 모양은 Python(qc 패키지)에 맡깁니다.
const state = {
  data: null,
  result: null,
  ready: false,
  busy: true,
  alertsExpanded: false,
  plot: null, // 그려진 관리도 div
};
let client;

function isUnavailable() {
  return !state.ready || state.busy;
}

function currentProduct() {
  return state.data?.products.find(product => product.name === $('product').value);
}

function updateControls() {
  const unavailable = isUnavailable();
  const hasProducts = Boolean(state.data?.products.length);
  $('file').disabled = unavailable;
  $('dropzone').classList.toggle('disabled', unavailable);
  $('product').disabled = unavailable || !hasProducts;
  $('stage').disabled = unavailable || !hasProducts;
  $('method').disabled = unavailable || !hasProducts;
  $('charts').setAttribute('aria-busy', String(state.busy));
}

async function runTask(operation) {
  if (isUnavailable()) return;
  state.busy = true;
  updateControls();
  try {
    await operation();
  } catch (error) {
    showAlert(error.message, 'error');
  } finally {
    state.busy = false;
    if (state.ready) showRuntime();
    updateControls();
  }
}

// qc_monitor처럼 UTF-8(BOM)과 CP949(엑셀 한글 CSV)를 모두 읽습니다.
async function readCsvFile(file) {
  if (!/\.csv$/i.test(file.name)) throw new Error(`${file.name}: .csv 파일만 올릴 수 있습니다.`);
  const buffer = await file.arrayBuffer();
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    return new TextDecoder('euc-kr').decode(buffer);
  }
}

async function loadFiles(fileList) {
  const files = [...(fileList ?? [])];
  if (!files.length) return;
  await runTask(async () => {
    const size = files.reduce((sum, file) => sum + file.size, 0);
    if (size > MAX_FILE_BYTES) throw new Error('CSV는 합쳐서 5 MB 이하로 올려주세요.');
    const payload = [];
    for (const file of files) payload.push({ name: file.name, text: await readCsvFile(file) });
    await loadPayload(payload, files.map(file => file.name).join(', '));
  });
  $('file').value = '';
}

// 읽은 CSV를 Python에 넘기고 화면을 다시 그립니다. (업로드와 예시 데이터가 함께 씁니다)
async function loadPayload(payload, label, choose = {}) {
  showRuntime('CSV 처리 중…');
  state.data = await client.request('load', { files: payload });
  $('upload-panel').classList.add('compact');
  $('upload-prompt').textContent = 'CSV 바꾸기';
  $('file').setAttribute('aria-label', '다른 CSV 파일 선택');
  $('file-name').textContent = label;
  $('file-name').title = label;
  $('baseline-n').textContent = state.data.baselineN;
  showAlert(`기능성분(mg/g) ${state.data.rows}행을 분석했습니다.${state.data.skipped ? ` 물성·미생물·중금속 등 다른 항목 ${state.data.skipped}행은 건너뛰었습니다.` : ''}`);
  renderIssues(state.data);
  renderProducts(state.data, choose.product ?? $('product').value);
  if (choose.stage) $('stage').value = choose.stage;
  renderStageOptions(currentProduct());
  await refresh();
}

// 처음 열면 예시 데이터(비타민C · 반제품)를 보여 줍니다. 실패해도 업로드는 그대로 쓸 수 있습니다.
async function loadExample() {
  await runTask(async () => {
    let text;
    try {
      const response = await fetch(new URL(`../sample/${EXAMPLE.file}`, import.meta.url));
      if (!response.ok) return;
      text = await response.text();
    } catch {
      return;
    }
    await loadPayload([{ name: EXAMPLE.file, text }], `예시 데이터: ${EXAMPLE.file}`, EXAMPLE);
  });
}

function clearChart(message) {
  closeExpanded();
  if (state.plot) window.Plotly.purge(state.plot);
  state.plot = null;
  $('charts').replaceChildren(element('div', message, 'empty'));
}

// 제품·관리도 종류가 바뀔 때마다 Python에 관리도를 요청합니다.
async function refresh() {
  state.result = null;
  state.alertsExpanded = false;
  renderAlarms(null, false);
  const product = currentProduct();
  if (!product) {
    clearChart('기능성분(mg/g) 데이터가 없습니다. 입력 데이터 점검을 확인하세요.');
    return;
  }
  if ($('stage').selectedOptions[0]?.disabled) {
    clearChart('선택한 관리도 종류의 데이터가 없습니다.');
    return;
  }
  clearChart('관리도를 계산하고 있습니다.');
  state.result = await client.request('chart', {
    product: product.name, stage: $('stage').value, method: $('method').value,
  });
  renderAlarms(state.result, state.alertsExpanded);
  await drawChart();
}

async function drawChart() {
  const { card, target } = chartCard(state.result);
  $('charts').replaceChildren(card);
  if (!target) return;
  const { data, layout, config } = state.result.figure;
  await window.Plotly.react(target, data, layout, config);
  state.plot = target;
}

// '크게 보기': 관리도 카드를 화면 전체로 펼치고 그래프를 그 크기에 맞게 다시 그립니다.
function toggleExpanded(card) {
  const expanded = !card.classList.contains('expanded');
  closeExpanded();
  if (!expanded) return;
  card.classList.add('expanded');
  document.body.classList.add('chart-expanded');
  const button = card.querySelector('.expand-chart');
  button.textContent = '닫기 (Esc)';
  button.setAttribute('aria-pressed', 'true');
  button.focus();
  resizePlot();
}

function closeExpanded() {
  const card = document.querySelector('.chart-card.expanded');
  if (!card) return;
  card.classList.remove('expanded');
  document.body.classList.remove('chart-expanded');
  const button = card.querySelector('.expand-chart');
  button.textContent = '크게 보기';
  button.setAttribute('aria-pressed', 'false');
  resizePlot();
}

function resizePlot() {
  if (state.plot) window.Plotly.Plots.resize(state.plot);
}

function loadPlotly() {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    const timer = setTimeout(() => {
      reject(new Error('그래프 라이브러리 다운로드 시간이 초과되었습니다.'));
    }, PLOTLY_TIMEOUT_MS);
    script.src = PLOTLY_URL;
    script.async = true;
    script.onload = () => {
      clearTimeout(timer);
      if (window.Plotly) resolve();
      else reject(new Error('Plotly 초기화에 실패했습니다.'));
    };
    script.onerror = () => {
      clearTimeout(timer);
      reject(new Error('Plotly를 내려받지 못했습니다. 네트워크 연결을 확인하세요.'));
    };
    document.head.append(script);
  });
}

function handleRuntimeFailure(error) {
  state.ready = false;
  showRuntime(error.message, true);
  updateControls();
}

async function initialize() {
  updateControls();
  try {
    const worker = new Worker(new URL('./analysis-worker.js', import.meta.url), { type: 'module' });
    client = new AnalysisClient(worker, showRuntime, handleRuntimeFailure);
    await Promise.all([client.request('init'), loadPlotly()]);
    state.ready = true;
    state.busy = false;
    showRuntime();
  } catch (error) {
    state.ready = false;
    state.busy = false;
    client?.fail(error);
    showRuntime(`${error.message} 연결을 확인한 뒤 다시 불러오세요.`, true);
  }
  updateControls();
  if (state.ready && !state.data) await loadExample();
}

function bindEvents() {
  $('retry-runtime').addEventListener('click', () => window.location.reload());
  $('alerts-more').addEventListener('click', () => {
    state.alertsExpanded = !state.alertsExpanded;
    renderAlarms(state.result, state.alertsExpanded);
  });
  $('charts').addEventListener('click', event => {
    const button = event.target.closest('.expand-chart');
    if (button) toggleExpanded(button.closest('.chart-card'));
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeExpanded();
  });
  $('file').addEventListener('change', event => loadFiles(event.target.files));
  for (const name of ['dragenter', 'dragover']) {
    $('dropzone').addEventListener(name, event => {
      event.preventDefault();
      if (!isUnavailable()) $('dropzone').classList.add('dragging');
    });
  }
  for (const name of ['dragleave', 'drop']) {
    $('dropzone').addEventListener(name, event => {
      event.preventDefault();
      $('dropzone').classList.remove('dragging');
      if (name === 'drop') loadFiles(event.dataTransfer.files);
    });
  }
  $('product').addEventListener('change', () => runTask(async () => {
    renderStageOptions(currentProduct());
    await refresh();
  }));
  $('stage').addEventListener('change', () => runTask(refresh));
  $('method').addEventListener('change', () => runTask(refresh));
}

window.csvLabStarted = true; // index.html의 로딩 실패 안내가 뜨지 않도록 표시
bindEvents();
initialize();
