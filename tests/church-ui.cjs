// 브라우저와 DOM 시험에서 같은 앱의 교회 선택·응답 순서를 검증한다.
module.exports = async function checkChurch() {
  const el = id => document.getElementById(id);
  const check = (ok, msg) => { if (!ok) throw Error(msg); };
  const pick = id => document.querySelector('[data-church="' + id + '"]').click();
  const list = () => el('churchList').textContent;
  const pending = [];
  const original = window.fetch;
  window.fetch = (url, options) => {
    if (!url.startsWith('church/')) return original(url, options);
    return new Promise(resolve => pending.push({ url, options, resolve }));
  };
  const answer = async (index, payload, ok = true) => {
    pending[index].resolve({ ok, json: async () => payload });
    await new Promise(resolve => setTimeout(resolve, 0));
  };
  const corona = { church: 'la-corona', year: 2027, timeZone: 'UTC', events: [
    { title: '연습 A', start: '2027-01-02T07:30:00Z', end: '2027-01-02T08:00:00Z' },
    { title: '연습 B', start: '2027-01-03', end: '2027-01-05', allDay: true }
  ] };
  const central = { church: 'la-central', year: 2027, events: [{ title: '중앙 예시', start: '2027-01-02' }] };
  check(document.querySelectorAll('[data-church="la-corona"]').length === 1, 'duplicate option');
  pick('la-corona'); pick('la-central'); pick('la-corona');
  check(pending[2].url === 'church/la-corona-2027.json?church=la-corona&year=2027', 'wrong url');
  check(pending[2].options.cache === 'no-store', 'cached feed');
  await answer(2, corona);
  await answer(1, central);
  await answer(0, null, false);
  check(list().includes('23:30') && list().includes('연습 B') && !list().includes('중앙 예시'), 'late response or LA time');
  check(el('churchTitle').textContent.includes('코로나교회'), 'name');
  check(localStorage.getItem('cal_church') === 'la-corona', 'saved choice');
  for (const [day, title] of [['01', '연습 A'], ['02', ''], ['03', '연습 B'], ['04', '연습 B'], ['05', '']]) {
    document.querySelector('#weeks [data-d="2027-01-' + day + '"]').click();
    const detail = el('dayDetail').textContent;
    check(title ? detail.includes(title) : !detail.includes('연습'), 'day ' + day);
  }
  pick('la-central');
  check(!list() && !el('dayDetail').textContent.includes('연습'), 'old event during load');
  await answer(3, central);
  check(list().includes('중앙 예시'), 'other church');
  pick('la-corona');
  await answer(4, { ...corona, events: [] });
  check(list().includes('이달에는 교회 일정이 없습니다'), 'empty month');
  const malformed = { ...corona, events: [{ allDay: true, start: '2027-14-01' }] };
  for (const bad of [malformed, central, { ...corona, year: 2026 }, { ...corona, error: 'unavailable' }, {}, null]) {
    pick('la-corona');
    await answer(pending.length - 1, bad, !!bad);
    check(!list() && el('churchStatus').textContent.includes('불러오지 못했습니다'), 'invalid response');
  }
  pick('la');
  check(el('churchStatus').textContent.includes('곧 준비'), 'unconfigured church');
  pick('');
  check(el('sec-church').hidden, 'no church');
  pick('la-corona');
  await answer(pending.length - 1, corona);
  window.fetch = original;
};
