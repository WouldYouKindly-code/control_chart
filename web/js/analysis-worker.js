// 파이썬 필요한 패키지들 내려받기
const INDEX_URL = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/';
let pyodide;
let initializePromise;

function progress(message) {
  self.postMessage({ type: 'progress', message });
}

async function initialize() {
  progress('Python 실행 환경을 내려받고 있습니다. 첫 실행은 시간이 걸릴 수 있습니다.');
  const { loadPyodide } = await import(`${INDEX_URL}pyodide.mjs`);
  pyodide = await loadPyodide({ indexURL: INDEX_URL });
  progress('pandas 분석 패키지를 준비하고 있습니다.');
  await pyodide.loadPackage(['pandas']);
  // qc 패키지(qc_monitor에서 가져온 분석 코드)를 Pyodide 파일 시스템에 넣은 뒤 analysis.py를 실행합니다.
  pyodide.FS.mkdirTree('/home/pyodide/qc');
  for (const name of QC_FILES) {
    pyodide.FS.writeFile(`/home/pyodide/qc/${name}`, await fetchText(`../python/qc/${name}`));
  }
  pyodide.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
  await pyodide.runPythonAsync(await fetchText('../python/analysis.py'));
}

const QC_FILES = ['__init__.py', 'config.py', 'load.py', 'spc.py', 'charts.py'];

async function fetchText(path) {
  // 분석 코드를 고친 뒤 예전 파일이 캐시에서 쓰이지 않도록 매번 서버에 확인합니다.
  const response = await fetch(new URL(path, import.meta.url), { cache: 'no-cache' });
  if (!response.ok) throw new Error(`분석 코드 불러오기 실패: ${path} (HTTP ${response.status})`);
  return response.text();
}

async function processRequest({ id, action, ...payload }) {
  try {
    initializePromise ??= initialize();
    await initializePromise;
    if (action === 'init') {
      self.postMessage({ id, result: { ready: true } });
      return;
    }
    const handler = pyodide.globals.get('handle_request');
    try {
      const response = JSON.parse(handler(JSON.stringify({ action, ...payload })));
      if (!response.ok) throw new Error(response.error);
      self.postMessage({ id, result: response.result });
    } finally {
      handler.destroy();
    }
  } catch (error) {
    self.postMessage({ id, error: error.message || '분석 실행 중 오류가 발생했습니다.' });
  }
}

// Serialize access to the interpreter even if callers issue concurrent requests.
let queue = Promise.resolve();
self.onmessage = event => {
  queue = queue.then(() => processRequest(event.data));
};
