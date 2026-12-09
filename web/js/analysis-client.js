const REQUEST_TIMEOUT_MS = 300_000;

export class AnalysisClient {
  constructor(worker, onProgress = () => { }, onFatal = () => { }) {
    this.worker = worker;
    this.pending = new Map();
    this.nextId = 0;
    this.closed = false;
    this.onFatal = onFatal;
    worker.onmessage = ({ data }) => {
      if (data.type === 'progress') {
        onProgress(data.message);
        return;
      }
      const pending = this.pending.get(data.id);
      if (!pending) return;
      clearTimeout(pending.timer);
      this.pending.delete(data.id);
      if (data.error) pending.reject(new Error(data.error));
      else pending.resolve(data.result);
    };
    worker.onerror = event => {
      event.preventDefault?.();
      this.fail(new Error('Python 실행 환경을 불러오지 못했습니다. 네트워크와 브라우저 지원을 확인하세요.'));
    };
    worker.onmessageerror = () => this.fail(new Error('분석 결과를 브라우저로 전달하지 못했습니다.'));
  }

  request(action, payload = {}, timeout = REQUEST_TIMEOUT_MS) {
    if (this.closed) return Promise.reject(new Error('분석 환경이 종료되었습니다. 다시 불러오세요.'));
    return new Promise((resolve, reject) => {
      const id = ++this.nextId;
      const timer = setTimeout(() => {
        this.fail(new Error('분석 환경의 응답 시간이 초과되었습니다. 네트워크를 확인한 뒤 다시 불러오세요.'));
      }, timeout);
      this.pending.set(id, { resolve, reject, timer });
      try {
        this.worker.postMessage({ ...payload, action, id });
      } catch (error) {
        this.fail(error);
      }
    });
  }

  fail(error) {
    if (this.closed) return;
    this.closed = true;
    this.worker.terminate();
    for (const pending of this.pending.values()) {
      clearTimeout(pending.timer);
      pending.reject(error);
    }
    this.pending.clear();
    this.onFatal(error);
  }
}
