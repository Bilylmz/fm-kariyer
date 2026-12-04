'use strict';
const $ = id => document.getElementById(id);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmt = (n, digits = 0) => n == null ? '—' : Number(n).toLocaleString('tr-TR', {maximumFractionDigits: digits, minimumFractionDigits: digits});
const day = s => s ? new Date(s + 'T12:00:00').toLocaleDateString('tr-TR') : '—';
const month = s => new Date(s + 'T12:00:00').toLocaleDateString('tr-TR', {month: 'long', year: 'numeric'});
const signed = (n, show = fmt) => (n > 0 ? '+' : '') + show(n);
const mascot = '<img src="/assets/mascot.webp" alt="">';
const icon = name => `<svg class="icon"><use href="#i-${name}"/></svg>`;

const titles = {overview: 'Genel bakış', squad: 'Kadro', search: 'Oyuncu arama', scout: 'Akıllı scout', compare: 'Karşılaştırma', lists: 'Transfer listesi', finance: 'Finans'};
const modes = {
  firsat: ['Fiyat/performans', 'Kalitesine göre değeri ve beklenen maaşı en düşük oyuncular. Kadro seviyenin altındakiler, ne kadar ucuz olurlarsa olsunlar girmez.'],
  elit: ['Elit fırsatlar', 'Bütçen ve maaş sınırın içinde, üst düzey kulüplerin ilk on birinde oynayabilecek kalitedekiler; en kaliteliden başlar. Kadro seviyene bakılmaz.'],
  kalite: ['En kaliteli', 'Yalnız bugünkü kalite: rol puanı, CA ve istikrar. Fiyat, yaş ve potansiyel sıralamayı etkilemez.'],
  hazir: ['Hazır transfer', 'Kadro seviyeni bugün en az 1 puan aşanlar, kalite sırasıyla. Yaş sınırı yoktur; istersen aşağıdan koy.'],
  maliyet: ['Düşük maliyet', 'Kadro seviyendeki oyunculardan toplam maliyeti en düşük olanlar: bilinen en düşük bedel ile seçtiğin süredeki tahmini maaş.'],
  potansiyel: ['Potansiyel', '23 yaş ve altında PA sırası. Kadro seviyesi aranmaz; bugün hazır olmayabilirler.'],
  genc: ['Genç yetenek', '21 yaş ve altında potansiyel, bugünkü kalite ve ucuzluk birlikte. Kadro seviyesi aranmaz.'],
  serbest: ['Serbest', 'Kulübü olmayan oyuncular, kalite sırasıyla. Maaşları tahmindir.'],
  sozlesme: ['Sözleşmesi biten', 'Sözleşmesi 12 ay içinde bitenler, fiyat/performans sırasıyla.']};
const radarAxes = {
  outfield: {'Hücum': ['finishing', 'off_the_ball', 'long_shots'], 'Pas': ['passing', 'vision', 'crossing'], 'Top tekniği': ['technique', 'dribbling', 'first_touch'], 'Hız': ['pace', 'acceleration', 'agility'],
    'Fizik': ['strength', 'jumping_reach', 'balance'], 'Çalışma': ['stamina', 'work_rate', 'teamwork'], 'Savunma': ['tackling', 'marking', 'positioning'], 'Zihin': ['decisions', 'anticipation', 'composure']},
  keeper: {'Refleks': ['reflexes', 'agility'], 'Elle kontrol': ['handling', 'punching'], 'Bire bir': ['one_on_ones', 'rushing_out'], 'Hava': ['aerial_reach', 'command_of_area'],
    'Dağıtım': ['kicking', 'throwing', 'passing'], 'Yer tutma': ['positioning', 'concentration'], 'Zihin': ['decisions', 'anticipation', 'composure']}};
const seriesColors = ['#c25a00', '#614485', '#1f7a5c', '#a32a16', '#2b5f9e'];

let state = {}, options = null, view = 'overview', polling = false, shownLoad = 0, shownLeagues = false, toastTimer, typingTimer;
let compareIds = [], lists = null, activeList = null, scoutMode = 'firsat', scoutPage = 0, scoutTotal = 0;
// Her listenin sırası, sayfası ve seçili oyuncusu ayrıdır; filtreler formdan okunur.
const tables = {squad: {sort: 'ca', down: true, page: 0, form: {}}, search: {sort: 'ca', down: true, page: 0, form: {}}};
const latest = {};

// --- Sunucu ve para ---------------------------------------------------------------

async function api(path, body) {
  let response;
  try {
    response = await fetch(path, body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  } catch { throw Error('Yerel uygulamaya erişilemiyor. FM Kariyer’i kapatıp yeniden aç.'); }
  const data = await response.json();
  if (!response.ok) throw Error(data.error || 'İşlem tamamlanamadı.');
  return data;
}
// Aynı bölüm için yalnız son isteğin yanıtı kullanılır; yavaş gelen eski yanıt yenisinin üstüne yazamaz.
async function newest(key, path) {
  const mine = latest[key] = Symbol();
  const data = await api(path);
  return latest[key] === mine ? data : null;
}
const guard = work => async (...args) => { try { return await work(...args); } catch (error) { toast(error.message); } };
function toast(text) {
  clearTimeout(toastTimer);
  $('toast').textContent = text;
  // Üst katman: açık bir pencerenin arkasında kalmaz.
  $('toast').hidePopover();
  $('toast').showPopover();
  toastTimer = setTimeout(() => $('toast').hidePopover(), 5000);
}
const euro = () => state.settings?.currency === 'EUR';
const rate = () => euro() ? state.settings.rate : 1;
const sign = () => euro() ? '€' : '£';
const money = n => n == null ? '—' : (n < 0 ? '-' : '') + sign() + fmt(Math.abs(n * rate()));
const unknown = n => n == null ? '<span class="unknown" title="Kayıttan okunamadı">bilinmiyor</span>' : money(n);
// Değer her yerde aynı gösterilir: okunamayan "bilinmiyor", güvenilmeyen soru işaretli.
const value = p => p.free ? 'bedelsiz' : ['sozlesme', 'madde'].includes(p.doubt) ? `<span class="unknown" title="${p.doubt === 'madde' ? 'Bu değer, kulübüne açık olmayan bir serbest kalma maddesiyle sınırlı; gerçek bedel daha yüksek olabilir' : 'Sözleşme bitişi okunamadığı için bu değer doğrulanamıyor'}">${money(p.value)} ?</span>` : p.value == null ? `<span class="unknown" title="${p.doubt === 'yas' ? 'Oyun, 31 yaş üstü uzun sözleşmeli oyunculara değer yazmıyor; bedelsiz demek değildir' : 'Kayıttan okunamadı'}">bilinmiyor</span>` : money(p.value);
// Para kutularına 5000000 da 5.000.000 da yazılabilir; ayırıcılar atılır, kutudan çıkınca binlik noktalar eklenir.
const digits = text => { const found = String(text ?? '').replace(/\D/g, ''); return found === '' ? '' : Number(found); };
const fromInput = text => digits(text) === '' ? '' : Math.round(digits(text) / rate());
const toInput = pounds => fmt(Math.round(pounds * rate()));

// --- Ortak parçalar ----------------------------------------------------------------

const place = code => options?.positions[code]?.name || code;
const short = code => options?.positions[code]?.short || code;
const positionsCell = p => `<td class="clip" title="${esc(p.positions.map(place).join(', '))}">${p.positions.slice(0, 3).map(short).join(' / ')}</td>`;
const clubLine = p => esc(p.club) + (p.loan ? ` · kiralık${p.loan_from ? ` (${esc(p.loan_from)})` : ''}` : '');
const nameCell = (p, extra = '') => `<td class="player-name"><button class="link" data-player="${p.id}">${esc(p.name)}</button><small>${clubLine(p)}${extra}</small></td>`;
const score = n => n == null ? '—' : `<span class="score">${fmt(n, 1)}</span>`;
const abilities = p => `<td><span class="rating">${p.ca || '?'}</span></td><td><span class="rating pa">${p.pa > 0 ? p.pa : '?'}</span></td>`;
const rowTools = p => `<td class="tools"><button class="subtle" data-compare="${p.id}" title="Karşılaştırmaya ekle" aria-label="${esc(p.name)} karşılaştırmaya ekle">${icon('compare')}</button><button class="subtle" data-follow="${p.id}" title="Transfer listesine ekle" aria-label="${esc(p.name)} transfer listesine ekle">${icon('list')}</button></td>`;
const attributeLabel = key => Object.values(options.attributes).map(group => group[key]).find(Boolean) || key;
const attributeGroups = keeper => Object.entries(options.attributes).filter(([title]) => title !== (keeper ? 'Teknik' : 'Kalecilik'))
  .map(([title, list]) => [title, title === 'Kalecilik' ? {...list, first_touch: options.attributes.Teknik.first_touch, passing: options.attributes.Teknik.passing} : list]);
const bar = (value, most) => `<div class="track"><i style="width:${most ? Math.max(0, Math.min(100, value / most * 100)) : 0}%"></i></div>`;

const clauseNames = {genel: 'Serbest kalma bedeli', yurt_disi: 'Yurt dışına serbest kalma', yurt_ici: 'Yurt içine serbest kalma', ust_lig: 'Üst lige serbest kalma', kume_duserse: 'Küme düşerse serbest kalma', yukselemezse: 'Yükselemezse serbest kalma', kosullu: 'Koşulu okunamayan madde'};
const chanceNames = {itibar: 'oyuncunun itibarı', kulup: 'kulübünün itibarı', lig: 'liginin itibarı', maas: 'maaşı', bedel: 'bedeli', sozlesme: 'sözleşme süresi'};
const chanceTitle = p => `${fmt(p.chance)} / 100. ` + Object.entries(p.chance_parts || {}).map(([key, share]) => `${chanceNames[key]} ${fmt(share * 100)}`).join(', ') + '. Gelme isteği kayıtta yoktur.';

function profileHtml(p) {
  const top = p.roles.slice(0, 6);
  return `<h2>${esc(p.name)}</h2><div class="detail-sub">${clubLine(p)}${p.league ? ` · ${esc(p.league)}` : ''}<br>${fmt(p.age)} yaş · ${esc(p.nations.filter(Boolean).join(', ') || 'uyruk bilinmiyor')}<br>${esc(p.positions.map(place).join(', '))}</div>
<div class="blocks"><div><div class="block ca">${p.ca || '?'}</div>CA</div><div><div class="block pa">${p.pa > 0 ? p.pa : '?'}</div>PA</div></div>
<div class="actions"><button class="primary" data-compare="${p.id}">Karşılaştır</button><button data-follow="${p.id}">Listeye ekle</button>${p.own ? `<button data-replace="${p.id}">Yerine daha iyisini bul</button>` : `<button data-cost="${p.id}">Maliyetini hesapla</button>`}</div>
<dl class="facts"><dt>Transfer değeri</dt><dd>${value(p)}</dd><dt title="Aynı mevki grubunda bu kalitedeki oyuncuların ortancası">Benzerlerinin değeri</dt><dd>${money(p.expected_value)}</dd>${p.clauses.map(([kind, amount]) => `<dt title="Serbest kalma maddesi">${clauseNames[kind]}</dt><dd>${money(amount)}</dd>`).join('')}<dt>Kulübün isteyeceği bedel</dt><dd>${unknown(null)}</dd>${p.chance_level ? `<dt title="${esc(chanceTitle(p))}">Gelme olasılığı (tahmin)</dt><dd>${p.chance_level}</dd>` : ''}<dt>Bugünkü maaşı / hafta</dt><dd>${unknown(p.wage)}</dd>${p.demand && !p.own ? `<dt title="Kayıttaki yeni sözleşmelerden hesaplanır; kesin değildir">Yeni maaşı (tahmin)</dt><dd>≈ ${money(p.demand)}<br><small>${money(p.demand_range[0])} – ${money(p.demand_range[1])}</small></dd>` : ''}<dt>Sözleşme sonu</dt><dd>${p.end ? day(p.end) : p.free ? 'yok' : unknown(null)}</dd>${p.loan_end ? `<dt>Kiralık bitişi</dt><dd>${day(p.loan_end)}</dd>` : ''}${p.agreed ? `<dt>Anlaştığı kulüp</dt><dd>${esc(p.agreed.club || 'okunamadı')}<br><small>${day(p.agreed.date)}</small></dd>` : ''}<dt>Ayak</dt><dd>${{left: 'sol', right: 'sağ', both: 'iki ayak'}[p.foot]}</dd><dt>Boy</dt><dd>${p.height ? p.height + ' cm' : '—'}</dd></dl>
<h3 class="group" title="FM Kariyer'in hesabı; Football Manager'ın resmî puanı değildir">Rol puanları</h3>${top.map(r => `<div class="attribute"><span>${esc(r.role)} <small>${short(r.position)}</small></span>${bar(r.score, 100)}<b>${fmt(r.score)}</b></div>`).join('')}
${attributeGroups(p.goalkeeper).map(([title, list]) => `<h3 class="group">${title}</h3>${Object.entries(list).map(([key, label]) => `<div class="attribute"><span>${label}</span>${bar(p.attributes[key], 20)}<b>${p.attributes[key] ?? '?'}</b></div>`).join('')}`).join('')}`;
}

const openPlayer = guard(async id => {
  const p = await newest('profile', '/api/player?id=' + id);
  if (!p) return;
  const panel = ['squad', 'search'].includes(view) && !$('profile').open;
  const target = panel ? $('detail') : $('profile').querySelector('.detail');
  target.innerHTML = profileHtml(p);
  target.scrollTop = 0;
  if (panel) {
    tables[view].selected = id;
    all('#rows tr').forEach(row => row.classList.toggle('selected', Number(row.dataset.id) === id));
  } else if (!$('profile').open) $('profile').showModal();
});

// --- Ekran geçişi ve kayıt durumu ----------------------------------------------------

function setView(next) {
  const list = v => ['squad', 'search'].includes(v);
  if (list(view) && next !== view) tables[view].form = readForm($('filters'));
  if (next !== view) document.querySelector('main').scrollTop = 0;
  view = next;
  all('nav button').forEach(b => { const on = b.dataset.view === view; b.classList.toggle('active', on); on ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'); });
  $('pageTitle').textContent = titles[view];
  const ready = state.status === 'ready' && options;
  $('blank').classList.toggle('hidden', Boolean(ready));
  all('[data-screen]').forEach(s => s.classList.toggle('hidden', !ready || s.dataset.screen !== view));
  $('playerSection').classList.toggle('hidden', !ready || !list(view));
  if (!ready) return;
  if (list(view)) {
    all('.search-only').forEach(e => e.classList.toggle('hidden', view !== 'search'));
    $('tableTitle').textContent = view === 'squad' ? state.club?.name || 'Kadro' : 'Kayıttaki bütün oyuncular';
    writeForm($('filters'), tables[view].form);
    fillRoles($('filters'), tables[view].form.role);
    fetchRows();
  } else ({overview: renderOverview, scout: renderScout, compare: renderCompare, lists: renderLists, finance: renderFinance})[view]();
}

function renderState() {
  const ready = state.status === 'ready', busy = state.status === 'loading';
  $('loadingLine').classList.toggle('hidden', !busy && !(ready && !state.leagues_ready));
  $('saveStatus').textContent = busy ? 'Kayıt okunuyor…' : ready ? state.club?.name || 'Kulüp seç' : state.status === 'error' ? 'Kayıt okunamadı' : 'Kayıt bekleniyor';
  $('savePath').textContent = ready ? `${state.path.split(/[\\/]/).pop()} · ${day(state.date)}` : '';
  $('reloadSave').disabled = busy || !state.path || (ready && !state.leagues_ready);
  $('openSave').disabled = busy;
  $('currency').textContent = sign();
  all('.unit').forEach(u => { u.textContent = sign(); });
  $('clubSelect').classList.toggle('hidden', !ready || state.managed.length < 2);
  if (ready) $('clubSelect').innerHTML = (state.club ? '' : '<option value="">Kulüp seç…</option>') + state.managed.map(m => `<option value="${m.id}" ${m.id === state.club?.id ? 'selected' : ''}>${esc(m.name)}</option>`).join('');
  $('blank').innerHTML = `${mascot}<strong>${busy ? 'Kariyerin yükleniyor' : state.status === 'error' ? 'Kayıt okunamadı' : 'Bir kariyer seç'}</strong>${esc(state.message || '')}`;
  $('dataNote').textContent = !ready ? '' : (euro() ? `Avro tutarları tahmini kurla (1 £ = ${fmt(state.settings.rate, 3)} €) hesaplanır; kayıtta sterlin tutulur.` : 'Tutarlar kayıttaki gibi sterlindir (£); oyunda başka para birimi seçtiysen orada farklı görünür.')
    + ' Rol puanı, kalite ve fiyat/performans FM Kariyer’in hesabıdır, oyunun resmî puanı değildir.' + (state.missing.length ? ` Bu kayıtta okunamayan bölümler: ${state.missing.join(', ')}.` : '') + (state.warnings ? ' Bazı kulüp bilgileri eksik okunmuş olabilir.' : '');
}

async function poll() {
  if (polling) return;
  polling = true;
  try {
    const before = state.status;
    state = await api('/api/state');
    const fresh = state.status === 'ready' && state.load !== shownLoad;
    if (fresh || (state.status === 'ready' && state.leagues_ready !== shownLeagues)) {
      options = await api('/api/options');
      shownLeagues = state.leagues_ready;
      fillOptions();
    }
    if (fresh) newCareer();
    renderState();
    if (fresh || state.status !== 'ready' || before !== 'ready') setView(view);
    if (state.notice && state.notice !== poll.notice) toast(state.notice);
    poll.notice = state.notice;
  } catch (error) { toast(error.message); }
  finally { polling = false; }
  if (state.status === 'loading' || (state.status === 'ready' && !state.leagues_ready)) setTimeout(poll, 700);
}

// Yeni kayıtta eski kariyerden hiçbir seçim kalmaz.
function newCareer() {
  shownLoad = state.load;
  compareIds = [];
  lists = activeList = null;
  scoutMode = 'firsat';
  scoutPage = 0;
  for (const table of Object.values(tables)) Object.assign(table, {sort: 'ca', down: true, page: 0, form: {}, selected: null});
  $('filters').reset();
  $('moreFilters').open = false;
  $('costForm').reset();
  $('costPlayer').innerHTML = '';
  if ($('profile').open) $('profile').close();
  squadOptions();
  resetScout();
  countCompare();
}

function squadOptions() {
  const squad = state.squad.map(p => `<option value="${p.id}">${esc(p.name)} · ${short(p.position)} · ${p.ca}</option>`).join('');
  $('replace').innerHTML = `<option value="">Dünya genelinde fırsatlar</option>${squad ? `<optgroup label="Kadromdaki oyuncudan daha iyisi">${squad}</optgroup>` : ''}`;
  $('compareSquad').innerHTML = `<option value="">Kadrondan ekle…</option>${squad}`;
}

function fillOptions() {
  const keep = (select, html) => { const value = select.value; select.innerHTML = html; select.value = value; if (select.selectedIndex < 0) select.value = ''; };
  const named = (title, rows, label = r => r.name) => `<option value="">${title}</option>` + rows.map(r => `<option value="${r.id}">${esc(label(r))}</option>`).join('');
  all('[data-positions]').forEach(s => keep(s, `<option value="">${s.dataset.positions}</option>` + Object.entries(options.positions).map(([code, p]) => `<option value="${code}">${p.name}</option>`).join('')));
  all('[data-countries]').forEach(s => keep(s, named('Bütün dünya', options.countries)));
  all('[data-nations]').forEach(s => keep(s, named('Fark etmez', options.nationalities)));
  all('[data-leagues]').forEach(s => { keep(s, named(options.leagues_ready ? 'Fark etmez' : 'Ligler okunuyor…', options.leagues, l => `${l.country || '?'} · ${l.name}`)); s.disabled = !options.leagues.length; s.title = 'Kayıt yalnız etkin liglerin tablosunu tutar; diğerleri için ülke filtresini kullan.'; });
  all('[data-attributes]').forEach(s => keep(s, '<option value="">Özellik</option>' + Object.entries(options.attributes).map(([title, list]) => `<optgroup label="${title}">${Object.entries(list).map(([key, label]) => `<option value="${key}">${label}</option>`).join('')}</optgroup>`).join('')));
  $('clubNames').innerHTML = options.clubs.map(c => `<option value="${esc(c)}">`).join('');
  ['filters', 'scoutForm'].forEach(id => fillRoles($(id)));
  $('modes').innerHTML = Object.entries(modes).map(([key, [label]]) => `<button type="button" data-mode="${key}">${label}</button>`).join('');
}

function fillRoles(form, value = form.elements.role.value) {
  const roles = options.positions[form.elements.position.value]?.roles || {}, select = form.elements.role;
  select.innerHTML = '<option value="">En iyi rolü</option>' + Object.entries(roles).map(([key, label]) => `<option value="${key}">${label}</option>`).join('');
  select.value = roles[value] ? value : '';
  select.disabled = !form.elements.position.value;
}

// --- Formlar -------------------------------------------------------------------------

const readForm = form => Object.fromEntries([...form.elements].filter(e => e.name).map(e => [e.name, e.type === 'checkbox' ? (e.checked ? e.value : '') : e.value]));
const writeForm = (form, values) => [...form.elements].filter(e => e.name && e.type !== 'checkbox').forEach(e => { e.value = values[e.name] ?? (e.name === 'sort' ? 'ca' : ''); });

// Formdaki değerleri API parametrelerine çevirir; para alanları sterline döner, boş alanlar gönderilmez. Sayısı yazılmayan özellikte kutuda görünen 15 geçerlidir.
function parameters(form) {
  const values = readForm(form), result = {};
  for (const element of form.elements) if (element.name && 'money' in element.dataset) values[element.name] = fromInput(values[element.name]);
  const attributes = [1, 2, 3, 4].filter(i => values['attr' + i]).map(i => `${values['attr' + i]}:${values['least' + i] || 15}`).join(',');
  if (attributes) result.attributes = attributes;
  for (const [key, value] of Object.entries(values)) if (value !== '' && !/^(attr|least)\d$/.test(key)) result[key] = value;
  return result;
}
const later = work => { clearTimeout(typingTimer); typingTimer = setTimeout(work, 230); };

// --- Kadro ve oyuncu arama --------------------------------------------------------------

function listParameters() {
  const table = tables[view], values = parameters($('filters'));
  if (view === 'squad') for (const key of Object.keys(values)) if (!['q', 'position', 'role'].includes(key)) delete values[key];
  return {...values, scope: view === 'squad' ? 'squad' : 'all', sort: table.sort, dir: table.down ? 'desc' : 'asc'};
}

const fetchRows = guard(async () => {
  const table = tables[view], form = $('filters').elements, values = listParameters();
  const filters = Object.keys(values).filter(k => !['q', 'position', 'role', 'sort', 'dir', 'scope'].includes(k)).length;
  $('filterCount').textContent = filters ? `${filters} etkin` : '';
  form.sort.value = table.sort;
  $('sortDir').textContent = table.down ? '↓' : '↑';
  $('sortDir').title = $('sortDir').ariaLabel = (table.sort === 'name' ? (table.down ? 'Z’den A’ya' : 'A’dan Z’ye') : table.sort === 'contract' ? (table.down ? 'En geç bitenden' : 'En erken bitenden') : table.down ? 'Büyükten küçüğe' : 'Küçükten büyüğe') + ' sıralı; ters çevir';
  all('th [data-sort]').forEach(b => b.dataset.sort === table.sort ? b.parentElement.setAttribute('aria-sort', table.down ? 'descending' : 'ascending') : b.parentElement.removeAttribute('aria-sort'));
  const result = await newest('rows', '/api/players?' + new URLSearchParams({...values, page: table.page}));
  if (!result) return;
  table.page = result.page;
  $('rows').innerHTML = result.rows.map(p => `<tr data-id="${p.id}">${nameCell(p)}<td class="num">${fmt(p.age)}</td>${positionsCell(p)}<td title="${esc(p.role || '')} · ${esc(place(p.position))}">${score(p.score)}</td>${abilities(p)}<td class="num">${value(p)}</td><td class="num">${money(p.wage)}</td><td>${day(p.end)}</td></tr>`).join('');
  $('empty').classList.toggle('hidden', result.total > 0);
  $('empty').innerHTML = view === 'squad' && !state.club ? `${mascot}<strong>Önce kulübünü seç</strong>Bu kayıtta birden fazla kulüp yönetiliyor; sağ üstten birini seç.` : `${mascot}<strong>Bu filtrelerle oyuncu bulunamadı</strong>Aramayı veya sınırları değiştirebilirsin.`;
  $('resultCount').textContent = `${fmt(result.total)} oyuncu`;
  $('range').textContent = result.total ? `${fmt(result.page * result.size + 1)}–${fmt(Math.min((result.page + 1) * result.size, result.total))} arası` : '';
  const pages = Math.max(1, Math.ceil(result.total / result.size));
  $('pageNo').textContent = `${result.page + 1} / ${pages}`;
  all('[data-page]').forEach(b => { b.disabled = b.dataset.page < 0 ? !result.page : result.page + 1 >= pages; });
  $('listWrap').scrollTop = 0;
  if (!result.total) $('detail').innerHTML = '<h2>Oyuncu profili</h2><div class="detail-sub">Listeden bir oyuncu seçtiğinde ayrıntılar burada görünür.</div>';
  else openPlayer(result.rows.some(p => p.id === table.selected) ? table.selected : result.rows[0].id);
});

function sortBy(key) {
  const table = tables[view];
  table.down = key === table.sort ? !table.down : ['ca', 'pa', 'score'].includes(key);
  table.sort = key;
  table.page = 0;
  fetchRows();
}
const filtersChanged = () => { tables[view].page = 0; fetchRows(); };

// --- Genel bakış --------------------------------------------------------------------------

const renderOverview = guard(async () => {
  const b = state.budget, ages = state.squad.map(p => p.age).filter(a => a != null);
  $('statClub').textContent = state.club?.name || 'Kulübünü seç';
  $('statLine').textContent = [state.club?.manager, `Oyun tarihi ${day(state.date)}`].filter(Boolean).join(' · ');
  if (!state.club) {
    $('stats').innerHTML = $('eleven').innerHTML = $('formation').innerHTML = '';
    $('analysis').innerHTML = '<div class="panel empty"><strong>Birden fazla kulüp yönetiyorsun</strong>Sağ üstten kulübünü seç; kadro, bütçe ve öneriler ona göre hazırlanır.</div>';
    return;
  }
  const a = await newest('squad', '/api/squad');
  if (a) showAnalysis(a, b, ages);
});

function showAnalysis(a, b = state.budget, ages = state.squad.map(p => p.age).filter(x => x != null)) {
  const stats = [['Kadro', fmt(state.squad.length)], ['Yaş ortalaması', ages.length ? fmt(ages.reduce((x, y) => x + y) / ages.length, 1) : '—'], ['İlk 11 kalitesi', fmt(a.average, 1)],
    [b ? `Transfer bütçesi, ${month(b.month)} sonu` : 'Transfer bütçesi', b ? money(b.transfer) : 'okunamadı'], ['Maaş bütçesinde boşluk / hafta', b ? money(b.wage_room) : 'okunamadı']];
  $('stats').innerHTML = stats.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join('');
  $('formation').innerHTML = a.formations.map(f => `<option value="${esc(f.id)}" ${f.id === a.formation ? 'selected' : ''}>${esc(f.name)}</option>`).join('');
  const detail = a.formations.find(f => f.id === a.formation).detail;
  $('formationNote').textContent = (detail ? `Kayıttaki taktik: ${detail}. Rolü okunamayan mevkilerde oyuncunun en iyi rolü alınır. ` : '') + 'Kalite; rol puanı, CA ve istikrardan hesaplanır.';
  const cell = c => c ? `<td class="player-name"><button class="link" data-player="${c.id}">${esc(c.name)}</button><small>${fmt(c.age)} yaş${c.loan ? ' · kiralık' : ''}${c.expiring ? ` · sözleşme ${day(c.end)}` : ''}</small></td><td class="num" title="${esc(c.role)}">${fmt(c.quality, 1)}</td>` : '<td class="unknown">oyuncu yok</td><td></td>';
  $('eleven').innerHTML = a.slots.map((s, i) => `<tr><td>${place(s.position)}</td><td><select class="small" data-role="${i}" aria-label="${place(s.position)} rolü"><option value="">En iyi rol</option>${Object.entries(options.positions[s.position].roles).map(([key, label]) => `<option value="${key}" ${key === s.role ? 'selected' : ''}>${label}</option>`).join('')}</select></td>${cell(s.first)}${cell(s.second)}<td class="num ${s.gap >= 8 ? 'loss' : ''}">${fmt(s.gap, 1)}</td></tr>`).join('');
  const most = Math.max(...a.ages.map(x => x.count)), wages = a.wages.groups[0]?.wage;
  const line = (label, value, width, text) => `<div class="attribute wide"><span>${label}</span>${bar(value, width)}<b>${text}</b></div>`;
  $('analysis').innerHTML = `
<div class="panel box"><h2>Transfer öncelikleri</h2>${a.priorities.length ? a.priorities.map((p, i) => `<div class="priority"><b>${i + 1}</b><div><strong>${place(p.position)}</strong><small>${p.name ? esc(p.name) + ': ' : ''}${esc(p.reasons.join(', '))}</small></div><button class="subtle" data-fill="${p.position}">Scout’ta ara</button></div>`).join('') : '<p class="note">Belirgin bir eksik görünmüyor.</p>'}</div>
<div class="panel box"><h2>Yaş dağılımı</h2>${a.ages.map(x => line(x.label, x.count, most, x.count)).join('')}</div>
<div class="panel box"><h2>12 ay içinde biten sözleşmeler</h2>${a.expiring.length ? `<dl class="facts">${a.expiring.map(p => `<dt><button class="link" data-player="${p.id}">${esc(p.name)}</button>${p.loan ? ' (kiralık)' : ''}</dt><dd>${day(p.end)}</dd>`).join('')}</dl>` : '<p class="note">A takımda yok.</p>'}</div>
<div class="panel box"><h2>Maaş dağılımı</h2>${a.wages.groups.map(g => line(g.label, g.wage, wages, money(g.wage))).join('')}<p class="note">A takım toplamı ${money(a.wages.total)} / hafta.${a.wages.unknown ? ` ${a.wages.unknown} oyuncunun maaşı bilinmiyor.` : ''}</p></div>
<div class="panel box"><h2>Mevki derinliği</h2><dl class="facts depth">${a.depth.map(d => `<dt>${place(d.position)} <b>${d.count}</b></dt><dd>${d.players.map(p => `${esc(p.name.split(' ').at(-1))} ${fmt(p.quality)}`).join(', ')}</dd>`).join('')}</dl><p class="note">Bir oyuncu oynayabildiği her mevkide sayılır; en iyi üçü kalitesiyle yazılır.</p></div>`;
}

const savePlan = guard(async body => showAnalysis(await api('/api/plan', body)));

// --- Akıllı scout ---------------------------------------------------------------------------

function resetScout() {
  const form = $('scoutForm'), b = state.budget;
  form.reset();
  if (b) {
    form.elements.budget.value = toInput(Math.max(0, b.transfer));
    form.elements.max_wage.value = b.wage_room > 0 ? toInput(b.wage_room) : '';
  }
  fillRoles(form, '');
  scoutPage = 0;
}

// Oyuncunun yerine aranırken onun en iyi mevkisi ve rolü hazır gelir; kullanıcı değiştirebilir.
function replaceRole() {
  const p = state.squad.find(x => x.id === Number($('replace').value));
  $('scoutForm').elements.position.value = p?.position || '';
  fillRoles($('scoutForm'), p?.role_id || '');
}

const scoutParameters = () => { const values = parameters($('scoutForm')); delete values.replace; return {...values, mode: scoutMode}; };

const renderScout = guard(async () => {
  const id = $('replace').value;
  $('modes').classList.toggle('hidden', Boolean(id));
  all('.replace-only').forEach(e => e.classList.toggle('hidden', !id));
  all('.scout-only, [data-export=scout]').forEach(e => e.classList.toggle('hidden', Boolean(id)));
  all('[data-mode]').forEach(b => { b.classList.toggle('active', b.dataset.mode === scoutMode); b.setAttribute('aria-pressed', b.dataset.mode === scoutMode); });
  $('scoutForm').elements.min_quality.placeholder = scoutMode === 'elit' ? 'Üst düzey kulüp' : 'Kadro seviyen';
  $('modeNote').textContent = id ? 'Aynı mevki ve rolde bugün daha iyi olanlar. Potansiyeli yüksek ama bugün daha iyi olmayanlar ayrı listededir.' : modes[scoutMode][1];
  if (id) return renderReplacements(id);
  $('current').innerHTML = '';
  const r = await newest('scout', '/api/scout?' + new URLSearchParams({...scoutParameters(), page: scoutPage}));
  if (!r) return;
  scoutPage = r.page;
  $('scoutTitle').textContent = r.title;
  $('scoutCount').textContent = `${fmt(r.total)} oyuncu`;
  const needed = r.mode === 'elit' && r.automatic && r.passed < r.total ? ` Üst düzey seviye ${fmt(r.floor, 1)} (en itibarlı 30 kulübün on birlerinin alt çeyreği). Bu sınırlarla bedeli bilinen ${r.passed ? `${fmt(r.passed)} oyuncu geçiyor` : 'geçen yok'}; ${r.passed ? 'altındakiler' : 'gösterilenler'} en yakın olanlar.` : r.floor != null && r.automatic ? ` İstenen en düşük kalite ${fmt(r.floor, 1)}: ${r.mode === 'elit' ? 'en itibarlı 30 kulübün on birlerinin alt çeyreği' : 'bu mevkide kadronun bugünkü seviyesi'}.` : '';
  $('modeNote').textContent += needed + leftOut(r);
  $('scoutResults').innerHTML = (r.total ? scoutTable(r.rows, r.page * r.size) : `<div class="empty">${mascot}<strong>Bu koşullarda bedeli doğrulanan oyuncu yok</strong>Bütçeyi, maaşı, en az kaliteyi ya da gelme olasılığını değiştirmeyi dene.</div>`) + (r.page ? '' : uncertain(r));
  $('scoutResults').scrollTop = 0;
  const pages = Math.max(1, Math.ceil(r.total / r.size));
  $('scoutPager').classList.toggle('hidden', pages < 2);
  $('scoutPage').textContent = `${r.page + 1} / ${pages}`;
  $('scoutRange').textContent = r.total ? `${fmt(r.page * r.size + 1)}–${fmt(Math.min((r.page + 1) * r.size, r.total))} arası` : '';
  all('[data-scout-page]').forEach(b => { b.disabled = b.dataset.scoutPage < 0 ? !r.page : r.page + 1 >= pages; });
});

// Elenen adaylar sessizce kaybolmaz: kaç kişinin neden gizlendiği yazılır.
const leftOut = r => (r.hidden ? ` Gelme olasılığı düşük görünen ${fmt(r.hidden)} oyuncu gizli; “Gelme olasılığı” alanından gösterebilirsin.` : '') + (r.agreed ? ` Başka kulüple anlaşmış ${fmt(r.agreed)} oyuncu çıkarıldı.` : '');
const uncertain = (r, extra) => r.uncertain_total ? `<h3 class="group inset">Kaliteli ama bedeli doğrulanamayan ${fmt(r.uncertain_total)} oyuncu</h3><p class="note inset">Bunlar bedelsiz ya da bütçene uygun demek değildir; fiyatı oyunda kontrol et. Kalite sırasıyla${r.uncertain_total > r.uncertain.length ? ` ilk ${r.uncertain.length}` : ''}.</p>${scoutTable(r.uncertain, 0, extra)}` : '';

function scoutTable(rows, start = 0, extra = null) {
  const years = $('scoutForm').elements.years.value;
  return `<table class="pairs"><thead><tr><th>Oyuncu</th><th class="num">Yaş</th><th>Mevki ve rol</th><th title="Rol puanı, CA ve istikrar, 0–100">Kalite</th><th>CA</th><th>PA</th><th class="num">Değer</th><th class="num" title="Altta: senin kulübünde isteyeceği maaş tahmini">Maaş</th><th>Sözleşme</th><th class="num" title="Bilinen en düşük bedel ile ${years} yıllık tahmini yeni maaş; pay yazdıysan içindedir. Kulüp daha fazlasını isteyebilir.">${years} yıl maliyet*</th><th title="Fiyat/performans, 0–100">F/P</th><th></th></tr></thead>${rows.map((p, i) => `<tbody><tr>${nameCell(p, p.league ? ` · ${esc(p.league)}` : p.country ? ` · ${esc(p.country)}` : '')}<td class="num">${fmt(p.age)}</td><td class="clip" title="${esc(place(p.position))} · ${esc(p.role)}">${short(p.position)} · ${esc(p.role)}</td><td title="Rol puanı ${fmt(p.score, 1)}">${score(p.quality)}</td>${abilities(p)}<td class="num">${value(p)}${p.fee_basis === 'madde' ? `<small title="Serbest kalma maddesi">madde ${money(p.fee)}</small>` : ''}</td><td class="num">${unknown(p.wage)}${p.demand == null ? '' : `<small title="Tahmini yeni maaş">yeni ≈ ${money(p.demand)}</small>`}</td><td>${day(p.end)}</td><td class="num">${p.cost == null ? '—' : '≈ ' + money(p.cost)}</td><td>${p.opportunity ? `<span class="score deal">${fmt(p.opportunity)}</span>` : `<span class="unknown" title="${p.fee == null ? 'Bedeli bilinmeyene fiyat/performans puanı verilmez' : 'Bugünkü kalitesi istenen seviyenin çok altında'}">—</span>`}</td>${rowTools(p)}</tr><tr class="why"><td colspan="12"><span>${start + i + 1}.</span> ${p.chance_level ? `<i class="chance" data-level="${p.chance_level}" title="Gelme olasılığı tahmini: ${fmt(p.chance)} / 100">Gelme: ${p.chance_level}</i> ` : ''}${esc(p.reason)}${extra ? extra(p) : ''}</td></tr></tbody>`).join('')}</table>`;
}

const renderReplacements = guard(async id => {
  const values = {...scoutParameters(), id};
  delete values.mode;
  const r = await newest('scout', '/api/replacements?' + new URLSearchParams(values));
  if (!r) return;
  const c = r.current;
  $('scoutTitle').textContent = `${c.name} yerine`;
  $('scoutCount').textContent = `${fmt(r.total)} daha iyi oyuncu`;
  $('modeNote').textContent += leftOut(r);
  $('current').innerHTML = `<dl class="stats strip"><div><dt>Karşılaştırılan rol</dt><dd>${short(c.position)} · ${esc(c.role)}</dd></div><div><dt>${esc(c.name)} rol puanı</dt><dd>${fmt(c.score, 1)}</dd></div><div><dt>Kalitesi</dt><dd>${fmt(c.quality, 1)}</dd></div><div><dt>CA / PA</dt><dd>${c.ca} / ${c.pa}</dd></div><div><dt>Maaşı / hafta</dt><dd>${money(c.wage)}</dd></div></dl>`;
  const differences = list => list.map(([key, n]) => `${attributeLabel(key)} ${signed(n)}`).join(', ');
  const extra = p => `<br>${p.better.length ? `<b class="gain">İyi: ${differences(p.better)}</b> ` : ''}${p.worse.length ? `<b class="loss">Kötü: ${differences(p.worse)}</b> ` : ''}${p.wage_change != null ? `Beklenen maaş farkı ${signed(p.wage_change, money)} / hafta.` : ''}`;
  $('scoutResults').innerHTML = `<h3 class="group inset">Hazır transfer: bugün daha iyi</h3>${r.ready.length ? scoutTable(r.ready, 0, extra) : '<p class="note inset">Bu bütçe ve sınırlarla daha iyi bir oyuncu bulunamadı.</p>'}
<h3 class="group inset">Gelecek yatırımı: bugün daha iyi değil, potansiyeli yüksek</h3>${r.future.length ? scoutTable(r.future, 0, extra) : '<p class="note inset">Uygun genç oyuncu yok.</p>'}${uncertain(r, extra)}`;
  $('scoutRange').textContent = r.total > r.ready.length ? `İlk ${r.ready.length} oyuncu gösteriliyor.` : '';
  $('scoutPager').classList.add('hidden');
});

// --- Karşılaştırma ----------------------------------------------------------------------------

function countCompare() {
  $('compareCount').textContent = compareIds.length;
  $('compareCount').classList.toggle('hidden', !compareIds.length);
}
function addCompare(id) {
  if (compareIds.includes(id)) return view === 'compare' ? undefined : toast('Bu oyuncu karşılaştırmada zaten var.');
  if (compareIds.length === 5) return toast('En fazla 5 oyuncu karşılaştırılabilir.');
  compareIds.push(id);
  countCompare();
  if (view === 'compare') renderCompare(); else toast(`Karşılaştırmaya eklendi (${compareIds.length}).`);
}

const renderCompare = guard(async () => {
  if (!compareIds.length) {
    latest.compare = null;
    $('compareResults').innerHTML = `<div class="empty">${mascot}<strong>Karşılaştırılacak oyuncu seç</strong>Üstteki kutudan ya da listelerdeki ok simgesinden en çok beş oyuncu ekleyebilirsin.</div>`;
    return;
  }
  const players = await newest('compare', '/api/compare?ids=' + compareIds.join(','));
  if (!players) return;
  const base = players[0], many = players.length > 1;
  // Renk, ilk oyuncuya göredir: yeşil daha iyi, kırmızı daha kötü.
  const row = (label, value, show = fmt, better = 1, title = '') => `<tr><th scope="row" title="${esc(title)}">${label}</th>${players.map(p => {
    const v = value(p), b = value(base), d = p === base || v == null || b == null || !better ? 0 : Math.sign(v - b) * better;
    return `<td class="${d > 0 ? 'better' : d < 0 ? 'worse' : ''}">${show(v)}</td>`;
  }).join('')}</tr>`;
  const group = title => `<tr class="part"><th colspan="${players.length + 1}">${title}</th></tr>`;
  const keepers = players.every(p => p.goalkeeper);
  const roleScore = (p, r) => p.roles.find(x => x.position === r.position && x.role === r.role)?.score;
  $('compareResults').innerHTML = `${$('radar').checked ? radar(players, keepers) : ''}<div class="table-wrap"><table class="compare"><thead><tr><th></th>${players.map((p, i) => `<th><i class="dot" style="background:${seriesColors[i]}"></i><button class="link" data-player="${p.id}">${esc(p.name)}</button><button class="subtle" data-drop="${p.id}" aria-label="${esc(p.name)} karşılaştırmadan çıkar">${icon('close')}</button><small>${clubLine(p)}</small></th>`).join('')}</tr></thead><tbody>
${group('Genel')}${row('Mevki', p => p.positions.slice(0, 3).map(short).join(' / '), esc, 0)}${row('Yaş', p => p.age, fmt, 0)}${row('CA', p => p.ca)}${row('PA', p => p.pa)}${row('Kalite', p => p.quality, v => fmt(v, 1), 1, 'En iyi rolündeki puanı, CA’sı ve istikrarı')}
${row('Transfer değeri', p => p.doubt ? null : p.value, unknown, -1)}${row('Bugünkü maaş / hafta', p => p.wage, unknown, -1)}${row('Yeni maaş (tahmin)', p => p.own ? null : p.demand, n => n == null ? '—' : '≈ ' + money(n), 0)}${row('Gelme olasılığı (tahmin)', p => p.chance_level, v => v || '—', 0)}${row('Sözleşme sonu', p => p.end, day, 0)}${row('Ayak', p => ({left: 'sol', right: 'sağ', both: 'iki ayak'}[p.foot]), esc, 0)}
${group(`Rol puanları (${esc(base.name)} rolleri)`)}${base.roles.slice(0, 5).map(r => row(`${short(r.position)} · ${esc(r.role)}`, p => roleScore(p, r), v => v == null ? '<span class="unknown" title="Bu mevkide oynayamıyor">—</span>' : fmt(v, 1))).join('')}
${attributeGroups(keepers).map(([title, list]) => group(title) + Object.entries(list).map(([key, label]) => row(label, p => p.attributes[key], fmt, ['eccentricity', 'punching'].includes(key) ? 0 : 1)).join('')).join('')}</tbody></table></div>${many ? `<p class="note inset">Renkler ${esc(base.name)} ile karşılaştırmadır: yeşil daha iyi, kırmızı daha kötü. Değer ve maaşta düşük olan iyidir.</p>` : ''}`;
});

function radar(players, keepers) {
  const axes = Object.entries(radarAxes[keepers ? 'keeper' : 'outfield']), c = 150, r = 108;
  const point = (i, value) => { const angle = i / axes.length * 2 * Math.PI - Math.PI / 2; return [c + Math.cos(angle) * r * value / 20, c + Math.sin(angle) * r * value / 20]; };
  const ring = value => axes.map((_, i) => point(i, value).map(n => n.toFixed(1)).join(',')).join(' ');
  const mean = (p, keys) => { const known = keys.map(key => p.attributes[key]).filter(v => v != null); return known.length ? known.reduce((a, b) => a + b) / known.length : 0; };
  return `<div class="radar"><svg viewBox="-50 0 400 300" role="img" aria-label="Özellik gruplarının ortalaması, 1–20">${[5, 10, 15, 20].map(v => `<polygon class="ring" points="${ring(v)}"/>`).join('')}${axes.map(([label], i) => { const [x, y] = point(i, 23); return `<text x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="${Math.abs(x - c) < 5 ? 'middle' : x > c ? 'start' : 'end'}">${label}</text>`; }).join('')}
${players.map((p, n) => `<polygon points="${axes.map(([, keys], i) => point(i, mean(p, keys)).map(x => x.toFixed(1)).join(',')).join(' ')}" style="stroke:${seriesColors[n]};fill:${seriesColors[n]}"/>`).join('')}</svg><div class="legend">${players.map((p, n) => `<span><i class="dot" style="background:${seriesColors[n]}"></i>${esc(p.name)}</span>`).join('')}<small>Her köşe, ilgili özelliklerin 1–20 ortalamasıdır.</small></div></div>`;
}

const findForCompare = guard(async () => {
  const q = $('compareSearch').value.trim();
  if (q.length < 2) return $('compareFound').classList.add('hidden');
  const r = await newest('find', '/api/players?' + new URLSearchParams({q}));
  if (!r) return;
  $('compareFound').innerHTML = r.rows.slice(0, 8).map(p => `<button type="button" data-add="${p.id}"><b>${esc(p.name)}</b> <small>${esc(p.club)} · ${fmt(p.age)} · ${p.ca}</small></button>`).join('') || '<p class="note">Oyuncu bulunamadı.</p>';
  $('compareFound').classList.remove('hidden');
});

// --- Transfer listesi ----------------------------------------------------------------------------

const renderLists = guard(async () => { const r = await newest('lists', '/api/lists'); if (r) showLists(r); });
const changeList = guard(async body => { const r = await api('/api/lists', body); lists = r; if (view === 'lists') showLists(r); return r; });

function showLists(r) {
  lists = r;
  if (!r.lists.some(l => l.id === activeList)) activeList = r.lists[0].id;
  const count = id => r.items.filter(i => i.list === id).length;
  $('listSelect').innerHTML = r.lists.map(l => `<option value="${esc(l.id)}" ${l.id === activeList ? 'selected' : ''}>${esc(l.name)} (${count(l.id)})</option>`).join('');
  $('listDelete').disabled = r.lists.length < 2;
  const items = r.items.filter(i => i.list === activeList), change = (item, key, show = fmt, good = 1) => {
    const n = item.since_last?.[key];
    return n ? ` <small class="${n * good > 0 ? 'gain' : 'loss'}" title="${day(item.since_last.date)} kaydından beri">${signed(n, show)}</small>` : '';
  };
  $('listCount').textContent = `${fmt(items.length)} oyuncu`;
  const groups = new Map();
  for (const item of items) { const key = item.player ? place(item.player.position) : 'Bu kayıtta bulunamayanlar'; groups.set(key, [...(groups.get(key) || []), item]); }
  const tail = item => `<td><select class="small" data-priority="${item.key}" aria-label="Öncelik">${[[1, 'Yüksek'], [2, 'Orta'], [3, 'Düşük']].map(([v, label]) => `<option value="${v}" ${v === item.priority ? 'selected' : ''}>${label}</option>`).join('')}</select></td><td><input class="small note-input" data-note="${item.key}" maxlength="2000" value="${esc(item.note)}" placeholder="Not ekle" aria-label="${esc(item.name)} notu"></td><td class="tools">${item.player ? `<button class="subtle" data-compare="${item.player.id}" title="Karşılaştırmaya ekle" aria-label="${esc(item.name)} karşılaştırmaya ekle">${icon('compare')}</button>` : ''}<button class="subtle" data-remove="${item.key}" title="Listeden çıkar" aria-label="${esc(item.name)} listeden çıkar">${icon('close')}</button></td>`;
  $('listRows').innerHTML = items.length ? `<table><thead><tr><th>Oyuncu</th><th class="num">Yaş</th><th class="num">CA</th><th class="num">PA</th><th>Kalite</th><th class="num">Değer</th><th class="num">Maaş</th><th>Sözleşme</th><th>Öncelik</th><th>Not</th><th></th></tr></thead>${[...groups].map(([title, rows]) => `<tbody><tr class="part"><th colspan="11">${esc(title)}</th></tr>${rows.map(item => {
    const p = item.player;
    return p ? `<tr>${nameCell(p)}<td class="num">${fmt(p.age)}</td><td class="num">${p.ca}${change(item, 'ca')}</td><td class="num">${p.pa}${change(item, 'pa')}</td><td>${score(p.quality)}</td><td class="num">${value(p)}${change(item, 'value', money, -1)}</td><td class="num">${money(p.wage)}${change(item, 'wage', money, -1)}</td><td>${day(p.end)}</td>${tail(item)}</tr>`
      : `<tr><td class="player-name">${esc(item.name)}<small>futbolu bırakmış ya da kayıttan çıkmış olabilir</small></td><td></td><td class="num">${item.last.ca}</td><td class="num">${item.last.pa}</td><td></td><td class="num">${money(item.last.value)}</td><td class="num">${money(item.last.wage)}</td><td><small>${day(item.last.date)} bilgisi</small></td>${tail(item)}</tr>`;
  }).join('')}</tbody>`).join('')}</table>` : `<div class="empty">${mascot}<strong>Bu liste boş</strong>Aramada, scout’ta ya da oyuncu profilinde “Listeye ekle” ile doldurabilirsin.</div>`;
}

async function follow(id) {
  if (!lists) lists = await api('/api/lists');
  const list = lists.lists.find(l => l.id === activeList) || lists.lists[0];
  const r = await api('/api/lists', {action: 'add', id, list: list.id});
  lists = r;
  if (view === 'lists') showLists(r);
  toast(`“${list.name}” listesine eklendi.`);
}

// Tek satırlık soru ya da onay penceresi; vazgeçilirse null döner.
function ask(title, text, value = null) {
  $('askTitle').textContent = title;
  $('askText').textContent = text;
  $('askInput').classList.toggle('hidden', value === null);
  $('askInput').value = value ?? '';
  $('askModal').returnValue = '';
  $('askModal').showModal();
  if (value !== null) $('askInput').select();
  return new Promise(done => { $('askModal').onclose = () => done($('askModal').returnValue === 'yes' ? $('askInput').value.trim() || true : null); });
}

// --- Finans ------------------------------------------------------------------------------------------

const renderFinance = guard(async () => {
  const rows = await newest('finance', '/api/finances'), b = state.budget;
  if (!rows) return;
  $('financeStats').innerHTML = b ? [[`Kalan transfer bütçesi · ${month(b.month)} sonu`, b.transfer], ['Maaş bütçesi / hafta', b.wage_budget], ['Maaş yükü / hafta', b.payroll], ['Maaş bütçesinde boşluk / hafta', b.wage_room]].map(([label, value]) => `<div><div class="label">${label}</div><div class="number">${money(value)}</div></div>`).join('') : '<div class="empty">Kulübün finans geçmişi bu kayıttan okunamadı; bütçe gösterilmiyor.</div>';
  const years = {}, sum = (list, key) => list.reduce((n, r) => n + r[key], 0);
  rows.forEach(r => (years[r.month.slice(0, 4)] ??= []).push(r));
  $('financeRows').innerHTML = Object.entries(years).reverse().map(([year, list]) => {
    const end = list.at(-1), net = sum(list, 'net');
    return `<tr><td><b>${year}</b>${list.length < 12 ? ` <span class="months">${list.length} ay</span>` : ''}</td><td class="num">${money(sum(list, 'total_income'))}</td><td class="num">${money(sum(list, 'total_expenditure'))}</td><td class="num ${net < 0 ? 'loss' : 'gain'}">${signed(net, money)}</td><td class="num">${money(end.transfer_budget_remaining)}</td><td class="num">${money(end.wage_budget_weekly)}</td><td class="num">${money(end.wage_payroll_weekly)}</td><td class="num">${money(end.balance)}</td></tr>`;
  }).join('');
  const paid = state.squad.filter(p => p.wage != null).sort((x, y) => y.wage - x.wage), total = paid.reduce((n, p) => n + p.wage, 0);
  $('wageTotal').textContent = paid.length ? `${paid.length} oyuncu · ${money(total * 52)} / yıl` : '';
  $('wageRows').innerHTML = paid.map(p => `<tr><td class="player-name"><button class="link" data-player="${p.id}">${esc(p.name)}</button></td><td class="num">${money(p.wage)}</td><td class="num">${money(p.wage * 52)}</td><td>${day(p.end)}</td></tr>`).join('');
  renderCost();
});

function renderCost() {
  const form = readForm($('costForm')), b = state.budget, n = key => (digits(form[key]) || 0) / rate();
  const fee = n('fee'), wage = n('wage'), other = n('other'), years = Math.min(6, Math.max(1, Math.round(Number(form.years)) || 1)), yearly = wage * 52;
  const left = (value, limit) => `<dd class="${limit < 0 ? 'loss' : 'gain'}">${money(value)}</dd>`;
  $('costResult').innerHTML = `<dl class="facts inset"><dt>Yıllık maaş (52 hafta)</dt><dd>${money(yearly)}</dd><dt>${years} yıllık maaş</dt><dd>${money(yearly * years)}</dd><dt><b>Toplam transfer maliyeti</b></dt><dd class="big">${money(fee + other + yearly * years)}</dd><dt>Yıl başına</dt><dd>${money((fee + other) / years + yearly)}</dd>${b ? `<dt>Transferden sonra kalan bütçe</dt>${left(b.transfer - fee, b.transfer - fee)}<dt>Maaş bütçesinde kalan / hafta</dt>${left(b.wage_room - wage, b.wage_room - wage)}` : ''}</dl><p class="note inset">Primler, maaş artışları ve satış gelirinden pay dahil değildir.${b ? ` Bütçe ${month(b.month)} sonu kaydındandır; imza ve menajer ücreti transfer bütçesinden düşülmez.` : ''}</p>`;
}

const costOf = guard(async id => {
  const p = await api('/api/player?id=' + id), form = $('costForm').elements;
  if ($('profile').open) $('profile').close();
  form.fee.value = p.fee == null ? '' : toInput(p.fee);
  form.wage.value = p.demand == null ? '' : toInput(p.demand);
  $('costPlayer').innerHTML = `<b>${esc(p.name)}</b> · değeri ${value(p)} · bugünkü maaşı ${unknown(p.wage)} / hafta${p.demand == null ? '' : ` · yeni maaş tahmini ${money(p.demand_range[0])} – ${money(p.demand_range[1])}`}. Kulübün isteyeceği bedel ve oyuncunun maaş isteği kayıtta yoktur; öğrenince kutulara yaz.`;
  setView('finance');
  toast(`${p.name}: ${p.fee == null ? 'bedeli doğrulanamıyor, sen yaz' : p.fee_basis === 'madde' ? 'bedel olarak serbest kalma maddesi yazıldı' : 'bedel yerine piyasa değeri yazıldı; kulübün istediğini öğrenince değiştir'}.`);
});

// --- Dışa aktarma ---------------------------------------------------------------------------------------

all('[data-export]').forEach(e => { e.innerHTML = 'Dışa aktar <button type="button" data-format="csv">CSV</button><button type="button" data-format="json">JSON</button>'; });
const exportFile = guard(async (target, format) => {
  const kind = target === 'list' ? (view === 'squad' ? 'squad' : 'players') : target;
  const args = kind === 'players' ? listParameters() : kind === 'scout' ? scoutParameters() : kind === 'compare' ? {ids: compareIds.join(',')} : {};
  const r = await api('/api/export', {kind, format, args});
  if (r.saved) toast(`${r.saved} kaydedildi.`);
});

// --- Olaylar ----------------------------------------------------------------------------------------------

const load = async path => { await api('/api/load', {path}); if ($('saveModal').open) $('saveModal').close(); await poll(); };

const actions = {
  player: id => openPlayer(Number(id)), compare: id => addCompare(Number(id)), add: id => { $('compareSearch').value = ''; $('compareFound').classList.add('hidden'); addCompare(Number(id)); },
  follow: guard(id => follow(Number(id))), drop: id => { compareIds = compareIds.filter(x => x !== Number(id)); countCompare(); renderCompare(); }, cost: costOf,
  replace: id => { if ($('profile').open) $('profile').close(); resetScout(); $('replace').value = id; replaceRole(); setView('scout'); },
  fill: position => { resetScout(); $('replace').value = ''; scoutMode = 'firsat'; $('scoutForm').elements.position.value = position; fillRoles($('scoutForm'), ''); setView('scout'); },
  mode: mode => { scoutMode = mode; scoutPage = 0; renderScout(); }, view: setView, sort: sortBy,
  page: step => { tables[view].page += Number(step); fetchRows(); }, scoutPage: step => { scoutPage += Number(step); renderScout(); },
  remove: key => changeList({action: 'remove', key}), format: (format, button) => exportFile(button.parentElement.dataset.export, format),
  close: (_, button) => button.closest('dialog').close()};
document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button) for (const key of Object.keys(button.dataset)) if (actions[key]) return actions[key](button.dataset[key], button);
  const row = event.target.closest('#rows tr');
  if (row) openPlayer(Number(row.dataset.id));
  if (event.target === $('profile')) $('profile').close();
  if (!event.target.closest('.finder')) $('compareFound').classList.add('hidden');
});

$('filters').onsubmit = $('scoutForm').onsubmit = $('costForm').onsubmit = event => event.preventDefault();
$('filters').oninput = event => {
  if (event.target.name === 'sort') return;
  if (event.target.name === 'position') fillRoles($('filters'), '');
  later(filtersChanged);
};
$('filters').elements.sort.onchange = event => sortBy(event.target.value);
$('sortDir').onclick = () => sortBy(tables[view].sort);
$('clearFilters').onclick = () => { writeForm($('filters'), {}); fillRoles($('filters'), ''); filtersChanged(); };
$('scoutForm').oninput = event => {
  if (event.target.name === 'position') fillRoles($('scoutForm'), '');
  if (event.target.name === 'replace') replaceRole();
  scoutPage = 0;
  later(renderScout);
};
$('clearScout').onclick = () => { const id = $('replace').value; resetScout(); $('replace').value = id; replaceRole(); renderScout(); };
$('formation').onchange = event => savePlan({formation: event.target.value});
$('eleven').onchange = () => savePlan({formation: $('formation').value, roles: all('[data-role]').map(s => s.value || null)});
$('compareSearch').oninput = () => later(findForCompare);
$('compareSquad').onchange = event => { if (event.target.value) addCompare(Number(event.target.value)); event.target.value = ''; };
$('compareClear').onclick = () => { compareIds = []; countCompare(); renderCompare(); };
$('radar').onchange = () => renderCompare();
$('costForm').oninput = renderCost;
all('[data-money]').forEach(input => input.addEventListener('change', () => { const n = digits(input.value); input.value = n === '' ? '' : fmt(n); }));

$('listSelect').onchange = event => { activeList = event.target.value; showLists(lists); };
$('listNew').onclick = async () => {
  const name = await ask('Yeni liste', 'Örneğin: Sol bek adayları', '');
  if (typeof name !== 'string') return;
  const r = await changeList({action: 'new-list', name});
  if (r) { activeList = r.lists.at(-1).id; showLists(r); }
};
$('listRename').onclick = async () => {
  const name = await ask('Listeyi yeniden adlandır', '', lists.lists.find(l => l.id === activeList).name);
  if (typeof name === 'string') changeList({action: 'rename-list', list: activeList, name});
};
$('listDelete').onclick = async () => {
  const list = lists.lists.find(l => l.id === activeList), count = lists.items.filter(i => i.list === list.id).length;
  if (await ask(`“${list.name}” silinsin mi?`, `İçindeki ${count} oyuncu ve notları da silinir; geri alınamaz.`)) changeList({action: 'delete-list', list: list.id});
};
$('listRows').onchange = event => {
  const {priority, note} = event.target.dataset;
  if (priority) changeList({action: 'update', key: priority, priority: Number(event.target.value)});
  if (note) changeList({action: 'update', key: note, note: event.target.value});
};
$('askForm').onsubmit = event => { event.preventDefault(); $('askModal').close('yes'); };

$('openSave').onclick = () => { $('saveInput').value = state.path || ''; $('loadError').textContent = ''; $('saveModal').showModal(); $('saveInput').focus(); };
$('browse').onclick = async () => {
  $('browse').disabled = true;
  try { const r = await api('/api/browse', {}); if (r.path) $('saveInput').value = r.path; } catch (error) { $('loadError').textContent = error.message; } finally { $('browse').disabled = false; }
};
$('saveForm').onsubmit = async event => { event.preventDefault(); try { await load($('saveInput').value.trim()); } catch (error) { $('loadError').textContent = error.message; } };
$('reloadSave').onclick = guard(() => load(state.path));
$('clubSelect').onchange = guard(async event => {
  if (!event.target.value) return;
  state = await api('/api/club', {id: Number(event.target.value)});
  newCareer();
  renderState();
  setView(view);
});
$('currency').onclick = () => { const form = $('currencyForm').elements; form.currency.value = state.settings.currency; form.rate.value = state.settings.rate; $('currencyForm').querySelector('.error').textContent = ''; $('currencyModal').showModal(); };
$('currencyForm').onsubmit = async event => {
  event.preventDefault();
  const form = event.target.elements, before = rate();
  try { state.settings = await api('/api/settings', {currency: form.currency.value, rate: Number(form.rate.value)}); }
  catch (error) { event.target.querySelector('.error').textContent = error.message; return; }
  $('currencyModal').close();
  // Yazılmış tutarlar yeni para biriminde aynı sterlini göstermeye devam eder.
  const convert = value => digits(value) === '' ? '' : fmt(Math.round(digits(value) / before * rate()));
  all('[data-money]').forEach(input => { input.value = convert(input.value); });
  for (const table of Object.values(tables)) for (const key of ['min_value', 'max_value', 'max_wage']) if (table.form[key]) table.form[key] = String(convert(table.form[key]));
  if (['squad', 'search'].includes(view)) tables[view].form = readForm($('filters'));
  renderState();
  setView(view);
};
setView('overview');
poll();
