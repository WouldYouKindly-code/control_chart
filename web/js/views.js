// Python 결과를 표시하는 코드입니다. 관리도 계산과 그래프 모양은 python/qc 패키지에 있습니다.
const ALERT_PREVIEW_ROWS = 5;
const BADGE = { 위험: 'danger', 주의: 'warning', 관찰: 'watch' };
export const $ = id => document.getElementById(id);

export function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function heading(text, scope = 'col') {
  const cell = element('th', text);
  cell.scope = scope;
  return cell;
}

function badge(level, text = level) {
  const cell = element('td');
  cell.append(element('span', text, `alert-badge ${BADGE[level] ?? 'watch'}`));
  return cell;
}

const num = (value, digits = 4) => {
  if (value === null || value === undefined) return '-';
  return Math.abs(value) >= 10 ** digits ? Math.round(value).toLocaleString('ko-KR') : Number(value.toPrecision(digits)).toString();
};
const cpk = value => (value === null || value === undefined ? '-' : value >= 10 ? '10 이상' : value.toFixed(2));

export function showAlert(message = '', kind = '') {
  const target = $('alert');
  target.hidden = !message;
  target.textContent = message;
  target.className = `alert ${kind}`;
}

export function showRuntime(message = '', error = false) {
  $('runtime-status').hidden = !message;
  $('runtime-message').textContent = message;
  $('runtime-status').classList.toggle('error', error);
  $('retry-runtime').hidden = !error;
}

// 입력 데이터 점검 (qc_monitor 전체 현황의 '입력 데이터 점검'과 같은 내용)
export function renderIssues(data) {
  const errors = data.issues.filter(issue => issue.level === '오류').length;
  $('issues-panel').hidden = false;
  $('issues-wrap').hidden = !data.issues.length;
  $('issues-note').textContent = data.issues.length
    ? `오류 ${errors}건 (해당 행은 분석에서 제외), 경고 ${data.issues.length - errors}건`
    : '통과: 기능성분 행에서 형식·필수 값·허용 값 오류가 없습니다.';
  const fragment = document.createDocumentFragment();
  for (const issue of data.issues) {
    const row = element('tr');
    row.append(
      badge(issue.level === '오류' ? '위험' : '주의', issue.level),
      element('td', issue.file),
      element('td', issue.row),
      element('td', issue.field),
      element('td', issue.message, 'alert-detail'),
    );
    fragment.append(row);
  }
  $('issues-body').replaceChildren(fragment);
}

export function renderProducts(data, current) {
  const select = $('product');
  select.replaceChildren();
  for (const product of data.products) {
    const option = element('option', `${product.name} · ${product.item}`);
    option.value = product.name;
    select.append(option);
  }
  if (!data.products.length) select.append(element('option', '기능성분 데이터 없음'));
  if (current && data.products.some(product => product.name === current)) select.value = current;
}

export function renderStageOptions(product) {
  for (const option of $('stage').options) {
    const base = option.textContent.replace(/ \(.*\)$/, '');
    const lots = product?.lots[option.value] ?? 0;
    option.disabled = !lots;
    option.textContent = lots ? `${base} (로트 ${lots})` : `${base} (데이터 없음)`;
  }
  const current = $('stage').selectedOptions[0];
  if (!current || current.disabled) {
    const first = [...$('stage').options].find(option => !option.disabled);
    if (first) $('stage').value = first.value;
  }
  $('setup-info').textContent = product
    ? `기능성분 ${product.item} (${product.unit}) · 기간 ${product.period[0]} ~ ${product.period[1]}`
    : '기능성분(mg/g) 데이터가 없습니다.';
}

export function renderAlarms(result, expanded) {
  const alarms = result?.alarms ?? [];
  $('data-alerts').hidden = !result;
  $('alert-head').replaceChildren();
  $('alert-levels').replaceChildren();
  $('alert-table-wrap').hidden = !alarms.length;
  $('alerts-more').hidden = alarms.length <= ALERT_PREVIEW_ROWS;
  $('alerts-more').setAttribute('aria-expanded', String(expanded));
  if (!result) return;
  const counts = ['위험', '주의', '관찰'].map(level => `${level} ${alarms.filter(a => a.severity === level).length}`).join(' · ');
  $('alert-note').textContent = alarms.length ? `${result.stage} 알람 ${alarms.length}건 (${counts})` : `${result.stage}: 이상 없음`;
  if (!alarms.length) return;

  const header = element('tr');
  for (const name of ['등급', '로트', '날짜', '규칙', '내용']) header.append(heading(name));
  $('alert-head').append(header);
  const fragment = document.createDocumentFragment();
  for (const alarm of expanded ? alarms : alarms.slice(0, ALERT_PREVIEW_ROWS)) {
    const row = element('tr');
    row.append(
      badge(alarm.severity),
      heading(alarm.lot, 'row'),
      element('td', alarm.date ?? '-'),
      element('td', alarm.rule),
      element('td', alarm.detail, 'alert-detail'),
    );
    fragment.append(row);
  }
  $('alert-levels').append(fragment);
  $('alerts-more').textContent = expanded ? '접기' : `더 보기 (${alarms.length - ALERT_PREVIEW_ROWS})`;
}

// 관리도 카드(제목·요약·그래프 영역). qc_monitor product.html의 관리도 카드와 같은 내용입니다.
export function chartCard(result) {
  const card = element('article', undefined, 'chart-card');
  const head = element('div', undefined, 'chart-card-head');
  const method = result.chart === 'X̄-R' ? ` · ${result.methodLabel}` : '';
  const title = result.chart ? `${result.chart} · 로트 ${result.k}개${result.summary ? ` · n=${result.summary.n}` : ''}${method}` : `로트 ${result.k}개`;
  head.append(element('h3', `${result.stage} · ${result.item}`), element('span', title, 'chart-type'));
  card.append(head);
  if (!result.figure) {
    card.append(element('p', result.message, 'chart-error'));
    return { card, target: null };
  }
  const expand = element('button', '크게 보기', 'secondary expand-chart');
  expand.type = 'button';
  expand.setAttribute('aria-pressed', 'false');
  head.append(expand);

  const s = result.summary;
  const spec = `${result.LSL === null ? '-' : num(result.LSL)} ~ ${result.USL === null ? '-' : num(result.USL)}`;
  const parts = [
    `${result.chart === 'X-Rs' ? 'X' : 'X̄'} UCL ${num(s.UCL)} / CL ${num(s.CL)} / LCL ${num(s.LCL)}`
      + (s.A2 ? ` (A₂ ${s.A2} × R̄ ${num(s.Rbar, 3)}` : s.MRbar ? ` (이동범위 MR̄ ${num(s.MRbar, 3)}` : '')
      + ((s.A2 || s.MRbar) ? `${s.uniform ? '' : `, n=${s.n} 기준 · n이 다른 로트는 계단형 한계`})` : ''),
    `${result.rLabel} UCL ${num(s.R_UCL, 3)} / CL ${num(s.R_CL, 3)}`,
    `규격 ${spec}${result.specHidden.length ? ' (관리한계보다 훨씬 넓어 그래프에 표시 안 함)' : ''}`,
    `Cpk(${result.cap.side}) ${cpk(result.cap.Cpk)} ${result.cap.grade}`,
  ];
  if (result.excluded.length) parts.push(`한계 계산 제외 ${result.excluded.join(', ')}`);
  card.append(element('p', parts.join(' · '), 'chart-limits'));
  if (result.provisional) card.append(element('p', '로트가 적어 관리한계는 참고용입니다.', 'hint'));
  const target = element('div', undefined, 'control-chart');
  card.append(target);
  return { card, target };
}
