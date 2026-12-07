'use strict';

// All HTTP access is kept here. The server identifies the user through its cookie.
const api = {
  async request(path, method = 'GET', body) {
    let response;
    try {
      response = await fetch(`/api/v1${path}`, {
        method, credentials: 'same-origin', headers: body === undefined ? {} : {'Content-Type': 'application/json'},
        ...(body === undefined ? {} : {body: JSON.stringify(body)})
      });
    } catch (_) { throw new Error('N�o foi poss�vel conectar ao servidor local. Verifique a conex�o e tente novamente.'); }
    let result;
    try { result = await response.json(); }
    catch (_) { throw new Error(`O servidor retornou uma resposta inv�lida (${response.status}).`); }
    if (!response.ok) {
      const error = new Error(result.error?.message || `Falha na solicita��o (${response.status}).`);
      error.code = result.error?.code;
      error.details = result.error?.details;
      error.status = response.status;
      throw error;
    }
    return result;
  },
  me: () => api.request('/auth/me'),
  auth: (mode, body) => api.request(`/auth/${mode}`, 'POST', body),
  logout: () => api.request('/auth/logout', 'POST', {}),
  catalog: (q = '', set = '') => api.request(`/catalog?${new URLSearchParams({q, set})}`),
  collection: () => api.request('/collection'),
  setQuantity: body => api.request('/collection', 'PUT', body),
  decks: () => api.request('/decks'),
  deck: id => api.request(`/decks/${encodeURIComponent(id)}`),
  saveDeck: (id, body) => api.request(id ? `/decks/${encodeURIComponent(id)}` : '/decks', id ? 'PUT' : 'POST', body),
  deleteDeck: id => api.request(`/decks/${encodeURIComponent(id)}`, 'DELETE'),
  importDeck: text => api.request('/decks/import', 'POST', {text}),
  validate: items => api.request('/decks/validate', 'POST', {items, formatId: 'standard-br'}),
  reserve: (id, preserved) => api.request(`/decks/${encodeURIComponent(id)}/reservation`, 'PUT', {preserved}),
  compare: body => api.request('/compare', 'POST', body),
  deckExamples: () => api.request('/deck-examples'),
  deckExample: id => api.request(`/deck-examples/${encodeURIComponent(id)}`),
  compareDeckExample: (id, body) => api.request(`/deck-examples/${encodeURIComponent(id)}/compare`, 'POST', body),
  price: body => api.request('/prices', 'POST', body)
};

const state = {
  user: null, cards: [], catalogResults: [], catalogVisible: 60, catalogSearchVersion: 0, catalogSearched: false,
  editorResults: [], editorVisible: 60, editorSearchVersion: 0, editorSearchTimer: null,
  collectionResults: [], collectionSearchVersion: 0, collectionLoading: false, collectionLoadError: '',
  editorQuery: '',
  collection: [], decks: [], coverage: '', sources: [], deckCoverage: '',
  collectionTab: 'catalog', deckTab: 'all', query: '', set: '', archetype: '', tournament: '', sort: 'name',
  draft: null, validation: null, importErrors: [], comparison: null,
  reservations: [], currentId: '', targetId: '', mode: 'preserve', deckMetrics: new Map(), routeVersion: 0
};
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const money = cents => cents == null ? 'Sem cota��o' : new Intl.NumberFormat('pt-BR', {style:'currency',currency:'BRL'}).format(cents / 100);
const LIGA_PROVIDER = 'Liga Pok�mon - m�dia de venda no marketplace (informada manualmente)';
function localDateTimeValue(value = new Date()) {
  const local = new Date(value.getTime() - value.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0,16);
}
function localDateTimeToIso(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) throw new Error('Informe a data e a hora da consulta.');
  const parsed = new Date(value);
  const [year, month, day, hour, minute] = value.split(/[T:-]/).map(Number);
  if (!Number.isFinite(parsed.getTime()) || parsed.getFullYear() !== year || parsed.getMonth() !== month - 1 || parsed.getDate() !== day || parsed.getHours() !== hour || parsed.getMinutes() !== minute) {
    throw new Error('Data ou hora local inv�lida. Confira o instante da consulta.');
  }
  return parsed.toISOString();
}
const date = value => { if (!value) return 'Data n�o informada'; const d = new Date(value.length === 10 ? `${value}T12:00:00` : value); return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleDateString('pt-BR'); };
const safeUrl = value => { try { const url = new URL(value); return ['http:', 'https:'].includes(url.protocol) ? url.href : ''; } catch (_) { return ''; } };
const tcgdexImageUrl = value => { const safe = safeUrl(value); if (!safe) return ''; try { const url = new URL(safe); return url.protocol === 'https:' && url.hostname === 'assets.tcgdex.net' ? url.href : ''; } catch (_) { return ''; } };
const sourceLink = (url, label = 'Consultar fonte') => safeUrl(url) ? `<a href="${esc(safeUrl(url))}" target="_blank" rel="noopener noreferrer">${esc(label)} ?</a>` : '';
const own = deck => !!state.user && (deck.isOwner === true || deck.ownerId === state.user.id);
const cardById = id => state.cards.find(card => card.id === id);
const playableName = item => item.name || state.cards.find(card => card.playableId === item.playableId)?.playableCard?.name || state.cards.find(card => card.playableId === item.playableId)?.name || item.playableId;
const empty = (title, text, action = '') => `<div class="empty"><div class="empty-symbol" aria-hidden="true">?</div><h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;
const loading = text => `<div class="loading" role="status">${esc(text)}</div>`;
const header = (eyebrow, title, text, actions = '') => `<div class="page-head"><div>${eyebrow ? `<span class="eyebrow">${esc(eyebrow)}</span>` : ''}<h1>${esc(title)}</h1>${text ? `<p>${esc(text)}</p>` : ''}</div>${actions ? `<div class="actions">${actions}</div>` : ''}</div>`;
const loginButton = '<button class="button dark" data-action="login">Entrar ou criar conta</button>';
const legalLabel = status => ({legal:'Legal no Padr�o',illegal:'Fora do Padr�o',unknown:'Legalidade pendente'}[status] || 'Legalidade pendente');
const errorText = error => {
  const details = error.details;
  const list = Array.isArray(details) ? details : details?.errors;
  const validation = details?.validation;
  return `${error.message}${Array.isArray(list) ? '\n' + list.map(issueText).join('\n') : ''}${validation?.errors?.length ? '\n' + validation.errors.map(issueText).join('\n') : ''}`;
};
const issueText = error => typeof error === 'string' ? error : `${error.line != null ? `Linha ${error.line}: ` : ''}${error.message || error.code || 'Pend�ncia n�o especificada'}`;
function toast(text, isError = false) {
  const node = $('#notice'); node.textContent = text; node.className = `notice${isError ? ' error' : ''}`; node.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => { node.hidden = true; }, isError ? 12000 : 6500);
}
async function busy(button, task) {
  if (button?.disabled) return;
  if (button) { button.disabled = true; button.setAttribute('aria-busy', 'true'); }
  try { return await task(); }
  catch (error) { toast(errorText(error), true); }
  finally { if (button) { button.disabled = false; button.removeAttribute('aria-busy'); } }
}
function requireUser() { if (state.user) return true; openAuth(); return false; }
function account() {
  $('#account').innerHTML = state.user ? `<span>${esc(state.user.username)}</span><button class="button small" data-action="logout">Sair</button>` : '<button class="button primary small" data-action="login">Entrar <span aria-hidden="true">?</span></button>';
}
function coverage() {
  return `<aside class="coverage"><strong>Cat�logo amostral.</strong> ${esc(state.coverage || 'A cobertura do cat�logo ainda n�o foi informada. N�o representa todas as cartas do formato.')}<br>${state.sources.map(source => sourceLink(typeof source === 'string' ? source : source.url || source.sourceUrl, source.name || source.provider || 'Fonte do cat�logo')).join(' ')}</aside>`;
}
async function refresh() {
  state.collectionSearchVersion++; state.collectionLoading = false; state.collectionLoadError = '';
  const [decks, collection] = await Promise.all([api.decks(), state.user ? api.collection() : Promise.resolve({items:[]})]);
  state.decks = decks.decks || []; state.deckCoverage = decks.coverage || ''; state.collection = collection.items || []; state.reservations = collection.reservations || [];
  state.collectionResults = [];
  state.deckMetrics.clear();
}
function mergeCatalog(cards) {
  const byId = new Map(state.cards.map(card => [card.id, card]));
  for (const card of cards || []) byId.set(card.id, card);
  state.cards = [...byId.values()];
}
function updateCatalogMeta(response) {
  state.coverage = response.coverage || state.coverage;
  state.sources = response.sources || state.sources;
}
function quantityFor(printId) { return state.collection.filter(item => item.printId === printId).reduce((sum, item) => sum + item.quantity, 0); }
function renderCard(card, editor = false, lot = null) {
  const status = ['legal','illegal'].includes(card.legality?.status) ? card.legality.status : 'unknown';
  const image = tcgdexImageUrl(card.imageUrl);
  const qty = lot ? lot.quantity : quantityFor(card.id);
  const action = editor ? 'add-draft' : 'quantity';
  return `<article class="catalog-card"><div class="card-art">${image ? `<img src="${esc(image)}" alt="${esc(card.name)}" loading="lazy" referrerpolicy="no-referrer">` : '<span class="card-placeholder" aria-hidden="true">?</span><span class="art-label">IMAGEM TCGDEX INDISPON�VEL</span>'}</div><div class="card-body"><span class="badge ${status}">${legalLabel(status)}</span><h3>${esc(card.name)}</h3><div class="card-meta">${esc(card.setName || card.setCode)} � ${esc(card.setCode)} ${esc(card.number)}<br>${esc(card.language || 'Idioma pendente')} � ${esc(card.finish || 'Acabamento pendente')}${lot?.condition && lot.condition !== 'unspecified' ? ` � ${esc(lot.condition)}` : ''}${lot?.reserved ? `<br>${lot.reserved} c�pias reservadas` : ''}</div><details class="card-details"><summary>Regras e fonte</summary><p>${esc(card.legality?.reason || 'Legalidade n�o verificada.')} ${esc(card.legality?.asOf ? `Verifica��o: ${date(card.legality.asOf)}.` : '')}</p>${card.playableCard?.equivalenceNote ? `<p>Equival�ncia: ${esc(card.playableCard.equivalenceNote)}</p>` : ''}${sourceLink(card.sourceUrl)} ${sourceLink(card.legality?.sourceUrl, 'Regra de legalidade')}</details><div class="card-tools"><label>${editor ? 'C�pias' : 'Possu�das'}<input type="number" required min="${editor ? '1' : '0'}" step="1" value="${editor ? '1' : qty}" aria-label="${editor ? 'Adicionar c�pias de' : 'Quantidade de'} ${esc(card.name)}" data-quantity="${esc(card.id)}"></label><button class="button small ${editor ? 'dark' : ''}" data-action="${action}" data-id="${esc(card.id)}" ${lot ? `data-condition="${esc(lot.condition || '')}"` : ''}>${editor ? '+ Adicionar' : 'Salvar'}</button></div>${editor ? '' : `<button class="text-button" data-action="price" data-id="${esc(card.id)}">Registrar cota��o manual</button><button class="text-button" data-action="liga-price" data-id="${esc(card.id)}">Registrar m�dia da Liga Pok�mon</button>`}</div></article>`;
}
function renderCollection() {
  const total = state.collection.reduce((sum, item) => sum + item.quantity, 0);
  const unique = new Set(state.collection.filter(item => item.quantity > 0).map(item => item.printId)).size;
  const mine = state.decks.filter(own).length;
  $('#main').innerHTML = header('SUA COLE��O, NOVAS POSSIBILIDADES', 'Seu pr�ximo deck come�a aqui.', 'Organize suas cartas f�sicas e descubra o que falta para levar uma nova lista � mesa.', '<a class="button dark" href="#editor">+ Criar deck</a>') + `<section class="stats" aria-label="Resumo da cole��o"><div class="stat"><div class="label">CARTAS NA COLE��O</div><div class="number">${state.user ? total : '-'}</div><span class="subtle">C�pias f�sicas cadastradas</span></div><div class="stat"><div class="label">IMPRESS�ES DIFERENTES</div><div class="number">${state.user ? unique : '-'}</div><span class="subtle">Expans�o, n�mero e variante</span></div><div class="stat highlight"><div class="label">SEUS DECKS</div><div class="number">${state.user ? mine : '-'}</div><span class="label">Uma cole��o. Muitas possibilidades.</span></div></section><section class="panel"><div class="panel-heading"><h2>Explore suas possibilidades</h2><span class="badge">PADR�O � BRASIL</span></div><div class="tabs" role="group" aria-label="Cartas exibidas"><button class="tab" data-action="collection-tab" data-value="catalog" aria-pressed="${state.collectionTab === 'catalog'}">Cat�logo de cartas</button><button class="tab" data-action="collection-tab" data-value="owned" aria-pressed="${state.collectionTab === 'owned'}">Minha cole��o</button></div><form id="search-form" class="filters"><label>Nome ou n�mero<input name="q" value="${esc(state.query)}" placeholder="Busque uma carta." type="search"></label><label>Expans�o<input name="set" value="${esc(state.set)}" placeholder="Nome ou c�digo"></label><button class="button dark">Buscar cartas <span aria-hidden="true">?</span></button></form>${coverage()}<div id="catalog-results" class="card-grid"></div></section>`;
  renderCatalogResults();
  if (state.collectionTab === 'owned' && state.user && !state.collectionLoading) loadOwnedCatalog();
}
function filteredCards() {
  const set = state.set.toLocaleLowerCase();
  return state.catalogResults.filter(card => `${card.setName || ''} ${card.setCode || ''}`.toLocaleLowerCase().includes(set));
}
function renderCatalogResults() {
  const root = $('#catalog-results'); if (!root) return;
  if (state.collectionTab === 'owned' && !state.user) { root.innerHTML = empty('Uma cole��o s� sua', 'Entre na sua conta para cadastrar cartas e continuar de onde parou.', loginButton); return; }
  if (state.collectionTab === 'owned') {
    if (state.collectionLoading) { root.innerHTML = loading('Carregando as impress�es da sua cole��o.'); return; }
    if (state.collectionLoadError) { root.innerHTML = empty('Cole��o incompleta',state.collectionLoadError,'<button class="button" data-action="retry-owned-catalog">Tentar carregar novamente</button>'); return; }
    const matchingLots = state.collection.filter(item => item.quantity > 0 && state.collectionResults.includes(item.printId));
    const lots = matchingLots.slice(0,state.catalogVisible);
    root.innerHTML = lots.map(lot => renderCard(cardById(lot.printId), false, lot)).join('') || empty('Sua cole��o est� come�ando', 'Busque uma carta no cat�logo para come�ar a cadastrar suas c�pias.', '<button class="button" data-action="collection-tab" data-value="catalog">Explorar cat�logo</button>');
    if (matchingLots.length) root.innerHTML += catalogPager(lots.length,matchingLots.length,'more-catalog');
    return;
  }
  const cards = filteredCards();
  const visible = cards.slice(0,state.catalogVisible);
  root.innerHTML = visible.map(card => renderCard(card)).join('') || (state.catalogSearched ? empty('Nenhuma carta encontrada','Tente outro nome, n�mero ou expans�o.') : empty('Busque uma carta','Digite um nome, n�mero ou c�digo de expans�o e selecione Buscar cartas. O cat�logo ser� consultado sob demanda.'));
  if (cards.length) root.innerHTML += catalogPager(visible.length,cards.length,'more-catalog');
}
function catalogPager(shown,total,action) { return `<div class="catalog-pager"><span role="status" aria-live="polite">Mostrando ${shown} de ${total} itens encontrados.</span>${shown < total ? `<button class="button small" type="button" data-action="${action}">Mostrar mais</button>` : ''}</div>`; }
function filterOwnedCatalog() {
  const q = state.query.toLocaleLowerCase(); const set = state.set.toLocaleLowerCase();
  const ids = new Set(state.collection.filter(item => item.quantity > 0).map(item => item.printId));
  state.collectionResults = state.cards.filter(card => ids.has(card.id) && `${card.name} ${card.number} ${card.setCode} ${card.id}`.toLocaleLowerCase().includes(q) && `${card.setName || ''} ${card.setCode || ''}`.toLocaleLowerCase().includes(set)).map(card => card.id);
}
async function searchCatalog(query,set) {
  const version = ++state.catalogSearchVersion;
  state.catalogResults = []; state.catalogVisible = 60;
  state.catalogSearched = Boolean(query || set);
  if (!query && !set) { renderCatalogResults(); return; }
  const root = $('#catalog-results'); if (!root) return;
  root.innerHTML = loading('Buscando no cat�logo oficial.');
  try {
    const response = await api.catalog(query || set,'');
    if (version !== state.catalogSearchVersion) return;
    mergeCatalog(response.cards); updateCatalogMeta(response);
    state.catalogResults = response.cards || [];
    state.catalogResults = state.catalogResults.filter(card => !set || `${card.setName || ''} ${card.setCode || ''}`.toLocaleLowerCase().includes(set.toLocaleLowerCase()));
    renderCatalogResults();
  } catch (error) { const currentRoot = $('#catalog-results'); if (version === state.catalogSearchVersion && currentRoot) currentRoot.innerHTML = empty('Busca indispon�vel',errorText(error),'<button class="button retry" data-action="retry-catalog">Tentar novamente</button>'); }
}
async function loadOwnedCatalog() {
  const version = ++state.collectionSearchVersion;
  const ids = [...new Set(state.collection.filter(item => item.quantity > 0).map(item => item.printId).filter(id => !cardById(id)))];
  if (!ids.length) { state.collectionLoadError = ''; filterOwnedCatalog(); renderCatalogResults(); return; }
  state.collectionLoadError = ''; state.collectionLoading = true; renderCatalogResults();
  let next = 0;
  try {
    await Promise.all(Array.from({length:Math.min(4,ids.length)},async () => {
      while (next < ids.length) {
        const id = ids[next++]; const response = await api.catalog(id,'');
        mergeCatalog((response.cards || []).filter(card => card.id === id)); updateCatalogMeta(response);
      }
    }));
    if (version !== state.collectionSearchVersion) return;
    filterOwnedCatalog();
    const missing = state.collection.filter(item => item.quantity > 0 && !cardById(item.printId));
    if (missing.length) state.collectionLoadError = `${missing.length} impress�o(�es) n�o foram encontradas no cat�logo atual. A lista n�o est� completa.`;
  } catch (error) { if (version === state.collectionSearchVersion) state.collectionLoadError = errorText(error); }
  finally { if (version === state.collectionSearchVersion) { state.collectionLoading = false; renderCatalogResults(); } }
}
function deckOptions(decks, selected, blank) { return `<option value="">${esc(blank)}</option>` + decks.map(deck => `<option value="${esc(deck.id)}" ${deck.id === selected ? 'selected' : ''}>${esc(deck.name)}</option>`).join(''); }
function renderDecks() {
  const archetypes = [...new Set(state.decks.map(deck => deck.archetype).filter(Boolean))].sort();
  const tournaments = [...new Set(state.decks.map(deck => deck.tournament?.name).filter(Boolean))].sort();
  const options = (values, selected) => values.map(value => `<option ${value === selected ? 'selected' : ''}>${esc(value)}</option>`).join('');
  $('#main').innerHTML = header('DA LISTA � MESA', 'Encontre seu pr�ximo deck.', 'Explore listas com origem identificada ou construa uma vers�o com a sua cara.', '<a href="#editor" class="button dark">+ Criar deck</a>') + `<section class="panel"><div class="tabs" role="group" aria-label="Origem dos decks">${[['all','Todos os decks'],['tournament','Torneios'],['mine','Meus decks']].map(([id,label]) => `<button class="tab" data-action="deck-tab" data-value="${id}" aria-pressed="${state.deckTab === id}">${label}</button>`).join('')}</div><form id="deck-filters" class="filters four"><label>Arqu�tipo<select name="archetype"><option value="">Todos os arqu�tipos</option>${options(archetypes,state.archetype)}</select></label><label>Torneio<select name="tournament"><option value="">Todos os torneios</option>${options(tournaments,state.tournament)}</select></label><label>Ordenar por<select name="sort"><option value="name" ${state.sort==='name'?'selected':''}>Nome do deck</option><option value="missing" ${state.sort==='missing'?'selected':''}>Menos cartas faltantes</option><option value="cost" ${state.sort==='cost'?'selected':''}>Menor custo completo</option></select></label><button class="button">Aplicar filtros</button></form><p class="subtle">${state.user ? "Ordenar por custo ou faltantes usa apenas as reservas salvas na sua conta, sem simular um deck atual. Totais incompletos ficam ao final." : "Entre na sua conta para ordenar por custo ou cartas faltantes."}</p><p class="coverage">${esc(state.deckCoverage || 'Listas de torneio s� aparecem ap�s verifica��o de todas as cartas e dos metadados. Listas da comunidade e demonstra��es s�o identificadas separadamente.')}</p><div id="deck-results" class="card-grid"></div></section>`;
  renderDeckResults();
}
function renderDeckResults() {
  const root = $('#deck-results'); if (!root) return;
  if (state.deckTab === 'mine' && !state.user) { root.innerHTML = empty('Seus decks ficam na sua conta', 'Entre para ver e editar seus decks privados.', loginButton); return; }
  let decks = state.decks.filter(deck => (state.deckTab !== 'tournament' || deck.origin === 'tournament') && (state.deckTab !== 'mine' || own(deck)) && (!state.archetype || deck.archetype === state.archetype) && (!state.tournament || deck.tournament?.name === state.tournament));
  decks.sort((a,b) => {
    const ma = state.deckMetrics.get(a.id), mb = state.deckMetrics.get(b.id);
    const va = state.sort === 'cost' ? (ma?.complete ? ma.knownCostCents : Infinity) : ma?.missingCopies ?? Infinity;
    const vb = state.sort === 'cost' ? (mb?.complete ? mb.knownCostCents : Infinity) : mb?.missingCopies ?? Infinity;
    return (state.sort === 'name' ? 0 : va - vb) || a.name.localeCompare(b.name, 'pt-BR');
  });
  root.innerHTML = decks.map(deck => {
    const metric = state.deckMetrics.get(deck.id);
    const origin = deck.origin === 'tournament' ? 'Torneio' : deck.origin === 'demo' ? 'Demonstra��o did�tica' : 'Comunidade';
    return `<article class="deck-card"><div class="deck-banner"></div><div class="deck-meta"><span class="badge">${origin}</span><span class="badge">${deck.visibility === 'private' ? 'Privado' : 'P�blico'}</span></div><h3>${esc(deck.name)}</h3><p>${esc(deck.archetype || 'Arqu�tipo n�o informado')} � ${esc(deck.author?.username || deck.author || 'Autoria n�o informada')}</p>${deck.tournament ? `<p>${esc(deck.tournament.name)}<br>${esc(date(deck.tournament.date))} � ${esc(deck.tournament.placement != null ? `${deck.tournament.placement}� lugar` : 'Coloca��o n�o informada')}</p>` : ''}${sourceLink(deck.sourceUrl || deck.tournament?.url, 'Fonte da lista')}${metric ? `<p><strong>${metric.missingCopies} c�pias faltantes</strong><br>${metric.complete ? money(metric.knownCostCents) : `${money(metric.knownCostCents)} conhecidos � estimativa incompleta`}</p>` : ''}${deck.notes ? `<p>${esc(deck.notes)}</p>` : ''}<div class="actions"><a class="button small" href="#deck/${encodeURIComponent(deck.id)}">Ver lista</a><button class="button primary small" data-action="target" data-id="${esc(deck.id)}">Comparar ?</button>${own(deck) ? `<a class="button small" href="#editor/${encodeURIComponent(deck.id)}">Editar</a>` : ''}</div></article>`;
  }).join('') || (state.deckTab === 'tournament'
    ? empty('Nenhum deck de torneio publicado', 'Consulte as listas de refer�ncia na �rea de exemplos de torneio.', '<a href="#tournaments" class="button">Exemplos de torneio</a>')
    : empty('Nenhum deck por aqui', 'Crie um deck ou ajuste os filtros para explorar outras listas.', '<a href="#editor" class="button">Criar meu deck</a>'));
}
function printDetails(printId) {
  const print = cardById(printId);
  if (!print) return {language:'Idioma n?o informado no cat?logo', finish:'Acabamento n?o informado no cat?logo'};
  return {language:print.language || 'Idioma n?o informado no cat?logo', finish:print.finish || 'Acabamento n?o informado no cat?logo'};
}
function renderValidation(validation, errors = []) {
  if (!validation && !errors.length) return '';
  const issues = [...errors, ...(validation?.errors || [])];
  const warnings = validation?.warnings || [];
  return `<div class="validation ${validation?.valid && !issues.length ? 'success' : ''}" role="status"><strong>${validation?.valid && !issues.length ? 'Lista validada pelo servidor' : 'A lista precisa de revis�o'}</strong>${issues.length ? `<ul>${issues.map(error => `<li>${esc(issueText(error))}</li>`).join('')}</ul>` : ''}${warnings.length ? `<ul>${warnings.map(warning => `<li>${esc(issueText(warning))}</li>`).join('')}</ul>` : ''}</div>`;
}
function draftItems() { return state.draft.items.map(({playableId, quantity, preferredPrintId}) => ({playableId, quantity, ...(preferredPrintId ? {preferredPrintId} : {})})); }
function reservationStatus(id) {
  const preserved = state.reservations.some(reservation => reservation.deckId === id && reservation.preserved);
  return `<p class="reservation-note">${preserved ? 'Este deck possui c�pias reservadas.' : 'Este deck n�o possui reservas salvas.'}</p>`;
}
function renderEditor() {
  if (!state.user) { $('#main').innerHTML = header('SEU JEITO DE JOGAR', 'Vamos montar um deck?', 'Entre na sua conta para importar, criar e salvar suas listas.') + empty('Seu espa�o de cria��o', 'Rascunhos podem ser salvos como privados. Publica��o exige uma lista validada.', loginButton); return; }
  const draft = state.draft; const total = draft.items.reduce((sum,item) => sum + item.quantity,0);
  $('#main').innerHTML = header('CONSTRUTOR DE DECKS', draft.id ? 'Ajuste sua estrat�gia.' : 'Uma nova lista, do seu jeito.', 'Monte por carta ou importe uma lista. Pend�ncias de legalidade permanecem vis�veis.', '<a href="#decks" class="button"> Voltar aos decks</a>') + `<div class="editor-grid"><section class="panel"><div class="panel-heading"><h2>Seu deck</h2><span class="count">${total} / 60 cartas</span></div><form id="deck-form" class="stack"><label>Nome do deck<input name="name" required maxlength="160" value="${esc(draft.name)}" placeholder="D� um nome � sua estrat�gia"></label><div class="form-grid"><label>Arqu�tipo (opcional)<input name="archetype" value="${esc(draft.archetype)}"></label><label>Visibilidade<select name="visibility"><option value="private" ${draft.visibility==='private'?'selected':''}>Privado � s� voc�</option><option value="public" ${draft.visibility==='public'?'selected':''}>P�blico � acess�vel por link</option></select></label></div><p class="subtle">Formato Padr�o � Brasil. A cole��o � cadastrada separadamente; adicionar uma carta ao deck n�o cria c�pias f�sicas.</p><div>${draft.items.map((item,index) => `<div class="editor-row"><span>${esc(playableName(item))}<small>${esc(cardById(item.preferredPrintId)?.setCode || '')} ${esc(cardById(item.preferredPrintId)?.number || '')}</small></span><input type="number" min="1" step="1" required value="${item.quantity}" data-draft-index="${index}" aria-label="Quantidade de ${esc(playableName(item))}"><button class="icon-button" type="button" data-action="remove-draft" data-index="${index}" aria-label="Remover ${esc(playableName(item))}">�</button></div>`).join('') || '<p class="subtle">Sua lista est� vazia. Adicione cartas pelo cat�logo ao lado ou importe abaixo.</p>'}</div>${renderValidation(state.validation,state.importErrors)}<div class="actions"><button class="button" type="button" data-action="validate">Validar lista</button><button class="button primary" type="submit">${draft.visibility === 'public' ? 'Salvar e publicar' : 'Salvar deck'}</button></div></form>${draft.id && draft.savedVisibility === 'public' ? `<p class="url-field">Link p�blico: <a href="#deck/${encodeURIComponent(draft.id)}">${esc(`${location.origin}/#deck/${encodeURIComponent(draft.id)}`)}</a></p>` : ''}<div class="import-box"><h3>Importar lista de texto</h3><p class="subtle">Uma linha por carta: <code>4 Nome SET 123</code> ou <code>4 &lt;printId&gt;</code>. Importar substitui as cartas do rascunho ap�s leitura sem erros.</p><form id="import-form" class="stack"><label>Lista<textarea name="text" rows="7" required spellcheck="false" placeholder="Cole a sua lista aqui"></textarea></label><button class="button" type="submit">Ler e validar importa��o</button></form></div>${draft.id ? `<div class="import-box"><h3>Deck f�sico montado</h3><p class="subtle">Reservar mant�m as c�pias indispon�veis para outros decks. A simula��o de compara��o � independente desta a��o.</p>${reservationStatus(draft.id)}<div class="actions"><button class="button small" data-action="reserve" data-id="${esc(draft.id)}" data-value="true">Reservar c�pias salvas</button><button class="button small" data-action="reserve" data-id="${esc(draft.id)}" data-value="false">Liberar reservas</button><button class="button small danger" data-action="delete" data-id="${esc(draft.id)}">Excluir deck</button></div></div>` : ''}</section><aside class="panel"><h2>Adicione cartas</h2><p class="subtle">Artes equivalentes ocupam a mesma identidade jog�vel, conforme as regras verificadas.</p><label>Buscar no cat�logo<input type="search" id="editor-search" placeholder="Nome, expans�o ou n�mero"></label>${coverage()}<div id="editor-catalog" class="card-grid editor-catalog"></div></aside></div>`;
  clearTimeout(state.editorSearchTimer); state.editorSearchVersion++; state.editorQuery = ''; state.editorResults = []; state.editorVisible = 60;
  renderEditorCatalog('');
}
function renderEditorCatalog(query) {
  const root = $('#editor-catalog'); if (!root) return;
  const cards = state.editorResults.slice(0,state.editorVisible);
  root.innerHTML = cards.map(card => renderCard(card,true)).join('') || empty(state.editorQuery.length >= 2 ? 'Nenhuma carta encontrada' : 'Busque uma carta',state.editorQuery.length >= 2 ? 'Nenhuma impress�o correspondeu a esta busca no cat�logo.' : 'Digite pelo menos duas letras, um n�mero ou um c�digo de expans�o.');
  if (state.editorResults.length) root.innerHTML += catalogPager(cards.length,state.editorResults.length,'more-editor');
}
function searchEditorCatalog(query) {
  clearTimeout(state.editorSearchTimer);
  state.editorQuery = query.trim(); state.editorResults = []; state.editorVisible = 60;
  const version = ++state.editorSearchVersion;
  renderEditorCatalog();
  if (state.editorQuery.length < 2) return;
  const initialRoot = $('#editor-catalog'); if (!initialRoot) return;
  initialRoot.innerHTML = loading('Buscando impress�es.');
  state.editorSearchTimer = setTimeout(async () => {
    if (!$('#editor-catalog')) return;
    try {
      const response = await api.catalog(state.editorQuery,'');
      if (version !== state.editorSearchVersion) return;
      mergeCatalog(response.cards); updateCatalogMeta(response);
      state.editorResults = response.cards || [];
      renderEditorCatalog();
    } catch (error) { if (version === state.editorSearchVersion && $('#editor-catalog')) $('#editor-catalog').innerHTML = empty('Busca indispon�vel',errorText(error)); }
  },250);
}
function syncDraft() {
  const form = $('#deck-form'); if (!form || !state.draft) return;
  const data = new FormData(form); Object.assign(state.draft, {name:data.get('name'), archetype:data.get('archetype'), visibility:data.get('visibility')});
  $$('[data-draft-index]', form).forEach(input => { state.draft.items[Number(input.dataset.draftIndex)].quantity = Number(input.value); });
}
function renderCompare() {
  $('#main').innerHTML = header('MAIS CLAREZA, MELHORES ESCOLHAS', 'O que falta para jogar?', 'Compare uma lista com sua cole��o e planeje suas pr�ximas cartas.') + (state.user ? `<section class="panel"><form id="compare-form"><div class="comparison-controls"><label>Deck que voc� quer montar<select name="target" required>${deckOptions(state.decks,state.targetId,'Selecione a lista alvo')}</select></label><label>Seu deck atual (opcional)<select name="current">${deckOptions(state.decks.filter(own),state.currentId,'Nenhum deck atual')}</select></label></div><fieldset><legend class="subtle">Como tratar as c�pias do deck atual?</legend><div class="mode-options"><label class="mode-option"><input type="radio" name="mode" value="preserve" ${state.mode==='preserve'?'checked':''}><span>Manter meu deck montado<small>As c�pias do deck atual ficam indispon�veis.</small></span></label><label class="mode-option"><input type="radio" name="mode" value="dismantle" ${state.mode==='dismantle'?'checked':''}><span>Desmontar meu deck atual<small>Reutiliza suas c�pias. Outros decks continuam reservados.</small></span></label></div></fieldset><div class="actions"><button class="button dark" type="submit">Comparar com minha cole��o ?</button><span class="subtle">Simular n�o altera sua cole��o nem suas reservas.</span></div></form></section><div id="comparison-results">${state.comparison ? comparisonHtml(state.comparison) : empty('Seu plano come�a com uma lista', 'Escolha o deck alvo e o destino das cartas do seu deck atual para ver as c�pias faltantes e os custos conhecidos.')}</div>` : empty('Compare com as cartas que voc� j� tem', 'Entre na sua conta para usar sua cole��o e suas reservas reais.', loginButton));
}
function comparisonHtml(result) {
  const s = result.summary;
  return `${renderValidation(result.validation)}<section class="stats" aria-label="Resultado da compara��o"><div class="stat"><div class="label">C�PIAS FALTANTES</div><div class="number">${esc(s.missingCopies)}</div><span class="subtle">Para completar a lista alvo</span></div><div class="stat highlight"><div class="label">${s.complete ? 'CUSTO ADICIONAL ESTIMADO' : 'CUSTO PARCIAL CONHECIDO'}</div><div class="number">${money(s.knownCostCents)}</div><span class="label">${s.complete ? 'Todas as faltantes t�m cota��o' : 'Estimativa incompleta'}</span></div><div class="stat"><div class="label">SEM COTA��O</div><div class="number">${esc(s.unpricedCopies)} <span class="subtle">c�pias</span></div><span class="subtle">${esc(s.unpricedItems)} identidades sem pre�o</span></div></section><section class="panel"><div class="panel-heading"><h2>Carta por carta</h2><span class="badge">${result.mode === 'dismantle' ? 'DESMONTAR ATUAL' : 'PRESERVAR ATUAL'}</span></div><p class="cost-note">${s.complete ? 'Estimativa baseada nas cota��es informadas, sujeita a disponibilidade e varia��es.' : 'O total soma apenas as cartas com cota��o. Cartas sem pre�o n�o s�o tratadas como gratuitas.'} Disponibilidade e pre�os consideram apenas impress�es com legalidade confirmada; cartas pendentes exigem revis�o. Consulte provedor, impress�o e data em cada linha. Valores manuais s�o privados da sua conta.</p><div class="table-wrap" tabindex="0" role="region" aria-label="Tabela de compara��o, role horizontalmente para ver todas as colunas"><table><caption>Quantidades agregadas por identidade jog�vel; reservas dos demais decks continuam descontadas.</caption><thead><tr><th scope="col">Carta</th><th scope="col">Necess�rias</th><th scope="col">Possu�das</th><th scope="col">Reservadas</th><th scope="col">Dispon�veis</th><th scope="col">Faltantes</th><th scope="col">Unit�rio</th><th scope="col">Subtotal</th></tr></thead><tbody>${result.rows.map(row => `<tr><td><strong>${esc(row.name)}</strong>${row.excludedOwned ? `<small>${row.excludedOwned} c�pias na cole��o exclu�das da disponibilidade por legalidade pendente.</small>` : ""}${(row.equivalenceNotes || []).map(note => `<small>Equival�ncia: ${esc(typeof note === 'string' ? note : note.message || note.note)}</small>`).join('')}${row.priceSource ? `<small>${esc(row.priceSource.provider)} � ${esc(date(row.priceSource.quotedAt))}<br>${esc(row.priceSource.printId)}<br>${esc(row.priceSource.condition || 'unspecified')} &middot; ${esc(state.cards.find(card => card.id === row.priceSource.printId)?.language || 'Idioma n�o informado')} &middot; ${esc(state.cards.find(card => card.id === row.priceSource.printId)?.finish || 'Acabamento n�o informado')}<br>${sourceLink(row.priceSource.sourceUrl, 'Fonte da cota��o')}</small>` : ''}</td><td>${row.required}</td><td>${row.owned}</td><td>${row.reserved}</td><td>${row.available}</td><td class="missing">${row.missing}</td><td>${money(row.unitPriceCents)}${state.cards.find(card => card.playableId === row.playableId) ? `<small><button class="text-button" data-action="price" data-id="${esc(row.priceSource?.printId || state.cards.find(card => card.playableId === row.playableId).id)}">Informar pre�o</button></small>` : ''}</td><td>${money(row.subtotalCents)}</td></tr>`).join('')}</tbody></table></div></section>`;
}
async function renderDetail(id, version) {
  const {deck} = await api.deck(id); if (version !== state.routeVersion) return;
  const isMine = own(deck);
  $('#main').innerHTML = header(deck.origin === 'tournament' ? 'LISTA DE TORNEIO' : deck.origin === 'demo' ? 'DEMONSTRA��O DID�TICA' : 'LISTA DA COMUNIDADE', deck.name, `${deck.visibility === 'public' ? 'P�blico' : 'Privado'} � ${deck.author?.username || deck.author || 'Autoria n�o informada'} � ${deck.archetype || 'Arqu�tipo n�o informado'}`, `<button class="button primary" data-action="target" data-id="${esc(id)}">Comparar ?</button>${isMine ? `<a class="button" href="#editor/${encodeURIComponent(id)}">Editar deck</a>` : ''}`) + `<section class="panel">${deck.tournament ? `<p><strong>${esc(deck.tournament.name)}</strong> � ${esc(date(deck.tournament.date))} � ${esc(deck.tournament.placement)}� lugar</p>` : ''}${sourceLink(deck.sourceUrl || deck.tournament?.url, 'Fonte da lista')}<p>${esc(deck.notes || '')}</p>${deck.visibility === 'public' ? `<p class="url-field">Link p�blico: <a href="#deck/${encodeURIComponent(id)}">${esc(`${location.origin}/#deck/${encodeURIComponent(id)}`)}</a></p>` : ''}<h2>${(deck.items || []).reduce((sum,item) => sum + item.quantity,0)} cartas na lista</h2><div class="table-wrap"><table><thead><tr><th scope="col">Quantidade</th><th scope="col">Carta</th><th scope="col">Impress�o preferida</th></tr></thead><tbody>${(deck.items || []).map(item => `<tr><td>${item.quantity}</td><td>${esc(playableName(item))}</td><td>${esc(item.preferredPrintId || 'N�o definida')}</td></tr>`).join('')}</tbody></table></div>${renderValidation(deck.validation)}</section>`;
}
const tournamentIndexLink = '<a class="button" href="#tournaments"> Voltar aos exemplos</a>';
const tournamentRetry = '<button class="button retry" data-action="retry-tournaments">Tentar novamente</button>';

function tournamentProvenance(example) {
  const event = example.tournament;
  const eventName = event?.name || 'Evento n�o informado';
  const eventDate = date(event?.date);
  const placement = typeof event?.placement === 'number' ? `${event.placement}� lugar` : event?.placement || 'Coloca��o n�o informada';
  const source = example.sourceName || 'Fonte da lista';
  return `<dl class="tournament-facts">
    <div><dt>Evento</dt><dd>${sourceLink(event?.url, eventName) || esc(eventName)}</dd></div>
    <div><dt>Data informada pela fonte</dt><dd>${esc(eventDate)}</dd></div>
    <div><dt>Coloca��o</dt><dd>${esc(placement)}</dd></div>
    ${example.player ? `<div><dt>Jogador</dt><dd>${esc(example.player)}</dd></div>` : ''}
    ${example.formatLabel ? `<div><dt>Formato da fonte</dt><dd>${esc(example.formatLabel)}</dd></div>` : ''}
    <div><dt>Fonte da composi��o</dt><dd>${sourceLink(example.sourceUrl, source) || esc(source)}</dd></div>
  </dl>`;
}

function tournamentCoverage({matchedCopies, unmappedCopies, coverageComplete}) {
  return `<p class="coverage"><strong>${coverageComplete === true ? 'Mapeamento completo.' : 'Cobertura parcial de mapeamento.'}</strong>
    C�pias mapeadas: ${esc(matchedCopies)} � C�pias sem correspond�ncia: ${esc(unmappedCopies)}.</p>`;
}

function tournamentArt(card, quantity = null) {
  let image = '';
  try {
    const url = new URL(card?.imageUrl);
    if (url.protocol === 'https:' && !url.username && !url.password) image = url.href;
  } catch (_) { /* Uma imagem inv�lida usa o mesmo placeholder de uma URL ausente. */ }
  return `<div class="tournament-art">
    ${image ? `<img src="${esc(image)}" alt="" width="250" height="350" loading="lazy" decoding="async" referrerpolicy="no-referrer" data-tournament-image>` : ''}
    <div class="tournament-art-placeholder"${image ? ' hidden' : ''}><span aria-hidden="true">?</span><span>Imagem indispon�vel</span></div>
    ${quantity === null ? '' : `<span class="tournament-quantity">${esc(quantity)} ${quantity === 1 ? 'c�pia' : 'c�pias'}</span>`}
  </div>`;
}

function tournamentListHtml(examples) {
  const cards = examples.map(example => `<article class="tournament-card">
    <figure class="tournament-cover">
      ${tournamentArt(example.coverCard)}
      ${example.coverCard ? `<figcaption>${sourceLink(example.coverCard.sourceCardUrl, example.coverCard.sourceName) || esc(example.coverCard.sourceName)}</figcaption>` : ''}
    </figure>
    <div class="tournament-card-info">
      <h2>${esc(example.name)}</h2>
      ${tournamentProvenance(example)}
      <p><strong>${esc(example.listedCopies)} cartas na lista</strong></p>
      ${tournamentCoverage(example)}
      <div class="actions"><a class="button dark small" href="#tournaments/${encodeURIComponent(example.id)}" aria-label="Ver lista de ${esc(example.name)}">Ver lista</a></div>
    </div>
  </article>`).join('');
  return header('', 'Exemplos de torneio', 'Veja listas de refer�ncia com a composi��o registrada na fonte e compare as c�pias mapeadas com sua cole��o.') + (cards
    ? `<div class="tournament-grid">${cards}</div>`
    : empty('Nenhum exemplo dispon�vel', 'As refer�ncias de torneio aparecem aqui quando est�o dispon�veis para consulta.'));
}

function tournamentDetailHtml(example) {
  return `<section class="panel" aria-labelledby="tournament-provenance-title">
    <h2 id="tournament-provenance-title">Dados da lista</h2>
    ${tournamentProvenance(example)}
    <p><strong>${example.items.length} linhas � ${esc(example.listedCopies)} cartas</strong></p>
    ${tournamentCoverage(example)}
    <p class="subtle">A legalidade � indicada por linha. O mapeamento identifica a carta no cat�logo.</p>
  </section>`;
}

function tournamentItemsHtml(items) {
  const cards = items.map(item => {
    const mapped = item.mappingStatus === 'matched';
    const legalStatus = item.legalityStatus === 'legal' || item.legalityStatus === 'illegal' ? item.legalityStatus : 'unknown';
    return `<li class="tournament-print">
      ${tournamentArt(item, item.quantity)}
      <div class="tournament-print-info">
        <h3>${sourceLink(item.sourceCardUrl, item.sourceName) || esc(item.sourceName)}</h3>
        <span class="card-meta">${esc(item.setCode)} ${esc(item.number)}</span>
        <div class="deck-meta">
          <span class="badge ${mapped ? '' : 'unknown'}">${mapped ? 'Mapeada' : 'Sem correspond�ncia'}</span>
          <span class="badge ${legalStatus}">${legalLabel(legalStatus)}</span>
        </div>
      </div>
    </li>`;
  }).join('');
  return `<section class="panel" aria-labelledby="tournament-items-title">
    <h2 id="tournament-items-title">Composi��o original</h2>
    <p class="subtle">As imagens ilustram as cartas indicadas pela fonte.</p>
    <ul class="tournament-gallery" role="list">${cards}</ul>
  </section>`;
}

function tournamentCompareForm(id) {
  if (!state.user) return empty('Compare com sua cole��o', 'Entre na sua conta para calcular as c�pias dispon�veis e as faltas das cartas mapeadas.', loginButton);
  return `<section class="panel" aria-labelledby="tournament-compare-title">
    <h2 id="tournament-compare-title">Compare com sua cole��o</h2>
    <p>O c�lculo usa as c�pias f�sicas das cartas mapeadas e considera as reservas. A disponibilidade f�sica n�o confirma a legalidade no Padr�o.</p>
    <form id="tournament-compare-form" data-id="${esc(id)}">
      <fieldset class="tournament-compare-options">
        <legend class="subtle">Como tratar as c�pias do deck atual?</legend>
        <label>Seu deck atual (opcional)<select name="current">${deckOptions(state.decks.filter(own), '', 'Nenhum deck atual')}</select></label>
        <div class="mode-options">
          <label class="mode-option"><input type="radio" name="mode" value="preserve" checked><span>Manter meu deck montado<small>As c�pias do deck atual ficam indispon�veis.</small></span></label>
          <label class="mode-option"><input type="radio" name="mode" value="dismantle"><span>Desmontar meu deck atual<small>Reutiliza suas c�pias. Outros decks continuam reservados.</small></span></label>
        </div>
      </fieldset>
      <button class="button dark" type="submit">Comparar com minha cole��o</button>
    </form>
  </section><div id="tournament-comparison-results"></div>`;
}

function tournamentComparisonHtml({rows, summary, mode}) {
  const {listedCopies, matchedCopies, unmappedCopies, knownMissingCopies, coverageComplete} = summary;
  const coverageText = coverageComplete === true
    ? 'Todas as c�pias da lista t�m uma identidade mapeada.'
    : 'Cobertura parcial. As faltas das c�pias sem correspond�ncia continuam indeterminadas.';
  const results = rows.map(row => `<tr>
    <th scope="row">${esc(row.name)}</th><td>${esc(row.required)}</td><td>${esc(row.owned)}</td>
    <td>${esc(row.reserved)}</td><td>${esc(row.available)}</td><td class="missing">${esc(row.missing)}</td>
  </tr>`).join('');
  return `<section class="panel" aria-labelledby="tournament-results-title">
    <h2 id="tournament-results-title" tabindex="-1">Resultado por c�pias</h2>
    <dl class="tournament-numbers">
      <div><dt>Faltas conhecidas nas cartas mapeadas</dt><dd>${matchedCopies > 0 ? esc(knownMissingCopies) : '-'}</dd></div>
      <div><dt>C�pias sem correspond�ncia</dt><dd>${esc(unmappedCopies)}</dd></div>
      <div><dt>C�pias mapeadas na lista</dt><dd>${esc(matchedCopies)} de ${esc(listedCopies)}</dd></div>
    </dl>
    <p class="coverage">${coverageText}</p>
    <p class="subtle">Modo: ${mode === 'dismantle' ? 'Desmontar meu deck atual' : 'Manter meu deck montado'}.</p>
    ${results ? `<div class="table-wrap tournament-table" tabindex="0" role="region" aria-label="Compara��o das cartas mapeadas">
      <table><caption>C�pias f�sicas por identidade de carta mapeada</caption><thead><tr><th scope="col">Carta</th><th scope="col">Necess�rias</th><th scope="col">Possu�das</th><th scope="col">Reservadas</th><th scope="col">Dispon�veis</th><th scope="col">Faltantes</th></tr></thead><tbody>${results}</tbody></table>
    </div>` : '<p>Nenhuma carta da lista tem correspond�ncia. Ainda n�o h� faltas calcul�veis.</p>'}
  </section>`;
}

async function renderTournaments(id, version) {
  if (id) {
    const {example} = await api.deckExample(id);
    if (version !== state.routeVersion) return;
    const actions = tournamentIndexLink + '<button class="button dark" data-action="jump-tournament-compare" aria-controls="tournament-compare">Comparar com minha cole��o</button>';
    $('#main').innerHTML = header('Exemplo de torneio', example.name, example.archetype || '', actions)
      + `<div id="tournament-detail">${tournamentDetailHtml(example)}</div>`
      + `<div id="tournament-items">${tournamentItemsHtml(example.items)}</div>`
      + `<div id="tournament-compare" tabindex="-1">${tournamentCompareForm(id)}</div>`;
  } else {
    const {examples} = await api.deckExamples();
    if (version !== state.routeVersion) return;
    $('#main').innerHTML = tournamentListHtml(examples);
  }
}

async function submitTournamentComparison(form, data) {
  const resultNode = $('#tournament-comparison-results');
  const fieldset = $('fieldset', form);
  const user = state.user;
  const hash = location.hash;
  const current = data.get('current');
  const stillOpen = () => form.isConnected && location.hash === hash && state.user === user;
  fieldset.disabled = true;
  resultNode.innerHTML = loading('Comparando as c�pias mapeadas com sua cole��o.');
  try {
    const result = await api.compareDeckExample(form.dataset.id, {mode:data.get('mode'), ...(current ? {currentDeckId:current} : {})});
    if (!stillOpen()) return;
    const detail = tournamentDetailHtml(result.example);
    const items = tournamentItemsHtml(result.example.items);
    const comparison = tournamentComparisonHtml(result);
    $('#tournament-detail').innerHTML = detail;
    $('#tournament-items').innerHTML = items;
    resultNode.innerHTML = comparison;
    $('#tournament-results-title', resultNode).focus();
  } catch (error) {
    if (!stillOpen()) return;
    resultNode.innerHTML = `<section class="panel" role="alert">
      <h2>N�o foi poss�vel comparar</h2><p class="form-error">${esc(errorText(error))}</p>
      ${error.status === 401 ? loginButton : ''}
    </section>`;
  } finally {
    fieldset.disabled = false;
  }
}

async function route() {
  const version = ++state.routeVersion;
  const [view = 'collection', rawId] = location.hash.slice(1).split('/');
  let id;
  try { id = rawId ? decodeURIComponent(rawId) : null; } catch (_) { id = null; }
  $$('[data-nav]').forEach(link => { if (link.dataset.nav === (['deck','editor'].includes(view) ? 'decks' : view)) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current'); });
  $('#main').innerHTML = loading('Carregando sua mesa.');
  try {
    if (view === 'tournaments') await renderTournaments(id,version);
    else if (view === 'deck' && id) await renderDetail(id,version);
    else if (view === 'editor') {
      if (id && state.user) {
        const {deck} = await api.deck(id); if (version !== state.routeVersion) return;
        if (!own(deck)) throw new Error('S� o dono pode editar este deck.');
        state.draft = {...deck, savedVisibility:deck.visibility, items:deck.items.map(item => ({...item}))};
      } else if (!state.draft || state.draft.id) state.draft = {name:'',archetype:'',visibility:'private',formatId:'standard-br',items:[]};
      state.validation = null; state.importErrors = []; renderEditor();
    } else if (view === 'decks') renderDecks();
    else if (view === 'compare') renderCompare();
    else renderCollection();
  } catch (error) {
    if (version !== state.routeVersion) return;
    if (view === 'tournaments') {
      const action = id && error.status === 404 ? tournamentIndexLink : tournamentRetry;
      const title = id ? 'N�o foi poss�vel carregar o exemplo' : 'N�o foi poss�vel carregar os exemplos';
      $('#main').innerHTML = header('', 'Exemplos de torneio', '') + empty(title, errorText(error), action);
    } else $('#main').innerHTML = empty('N�o foi poss�vel abrir esta p�gina', error.status === 404 || error.status === 403 ? 'O deck n�o est� dispon�vel. Ele pode ser privado, ter sido removido ou ter a publica��o revogada.' : errorText(error), '<button class="button retry" data-action="retry">Tentar novamente</button>');
  }
  if (version === state.routeVersion) $('#main').focus({preventScroll:true});
}
let authMode = 'login';
function openAuth() { authMode = 'login'; $('#auth-form').reset(); updateAuth(); $('#auth-dialog').showModal(); }
function updateAuth() {
  $('#auth-title').textContent = authMode === 'login' ? 'Entre na sua conta' : 'Crie sua conta local';
  $('#auth-form button[type=submit]').textContent = authMode === 'login' ? 'Entrar' : 'Criar conta';
  $('#auth-toggle').textContent = authMode === 'login' ? 'Criar uma conta' : 'J� tenho conta';
  $('#auth-form [name=password]').autocomplete = authMode === 'login' ? 'current-password' : 'new-password'; $('#auth-error').textContent = '';
}
function openPrice(id, flow = 'manual') {
  if (!requireUser()) return;
  const card = cardById(id); const form = $('#price-form'); form.reset();
  const isLiga = flow === 'liga';
  form.elements.printId.value = id; form.elements.flow.value = flow;
  form.elements.quotedAt.value = localDateTimeValue();
  form.elements.provider.value = isLiga ? LIGA_PROVIDER : '';
  form.elements.provider.readOnly = isLiga;
  form.elements.condition.value = 'unspecified';
  form.elements.sourceUrl.required = true;
  $('#price-title').textContent = isLiga ? 'Registrar m\u00e9dia da Liga Pok\u00e9mon' : 'Registrar cota\u00e7\u00e3o manual';
  $('#price-value-label').firstChild.textContent = isLiga ? 'M\u00e9dia por c\u00f3pia exibida (R$)' : 'Pre\u00e7o por c\u00f3pia (R$)';
  $('#price-provider-label').hidden = isLiga;
  $('#price-instructions').textContent = isLiga
    ? 'Cole a URL exata da carta e confira a se\u00e7\u00e3o \u201cPre\u00e7o M\u00e9dio de Venda no Marketplace\u201d. Transcreva o valor referente ao acabamento indicado. N\u00e3o use oferta individual nem a se\u00e7\u00e3o de vendas recentes.'
    : 'Registre manualmente o valor com URL exata da carta e instante da consulta.';
  $('#price-provenance-note').textContent = isLiga
    ? 'Liga Pok\u00e9mon: m\u00e9dia informada manualmente. Confirme a impress\u00e3o acima. Idioma pode n\u00e3o ser discriminado pela m\u00e9dia; a condi\u00e7\u00e3o inicial \u201cn\u00e3o especificada\u201d n\u00e3o presume NM.'
    : 'A condi\u00e7\u00e3o \u201cn\u00e3o especificada\u201d n\u00e3o presume NM. Idioma e acabamento v\u00eam da impress\u00e3o selecionada.';
  $('#price-card').innerHTML = card
    ? `<strong>${esc(card.name)} \u00b7 ${esc(card.setName || card.setCode)} ${esc(card.number)}</strong><br><span>Idioma: ${esc(card.language || 'n\u00e3o informado')} \u00b7 Acabamento: ${esc(card.finish || 'n\u00e3o informado')}</span>`
    : esc(id);
  $('#price-error').textContent = ''; $('#price-dialog').showModal();
}

document.addEventListener('click', async event => {
  const close = event.target.closest('[data-close]'); if (close) { document.getElementById(close.dataset.close).close(); return; }
  if (event.target.closest('#auth-toggle')) { authMode = authMode === 'login' ? 'register' : 'login'; updateAuth(); return; }
  const button = event.target.closest('[data-action]'); if (!button) return;
  const {action,id,value} = button.dataset;
  if (action === 'login') return openAuth();
  if (action === 'retry') return busy(button, async () => { await refresh(); await route(); });
  if (action === 'retry-tournaments') return route();
  if (action === 'jump-tournament-compare') {
    const section = $('#tournament-compare');
    section.focus({preventScroll:true});
    section.scrollIntoView({block:'start'});
    return;
  }
  if (action === 'collection-tab') { state.collectionTab = value; state.catalogVisible = 60; renderCollection(); return; }
  if (action === 'more-catalog') { state.catalogVisible += 60; renderCatalogResults(); return; }
  if (action === 'more-editor') { state.editorVisible += 60; renderEditorCatalog(); return; }
  if (action === 'retry-catalog') { searchCatalog(state.query,state.set); return; }
  if (action === 'retry-owned-catalog') { loadOwnedCatalog(); return; }
  if (action === 'deck-tab') { state.deckTab = value; renderDecks(); return; }
  if (action === 'price') return openPrice(id, 'manual');
  if (action === 'liga-price') return openPrice(id, 'liga');
  if (action === 'target') { state.targetId = id; state.comparison = null; if (location.hash === '#compare') renderCompare(); else location.hash = '#compare'; return; }
  if (action === 'logout') return busy(button, async () => {
    await api.logout(); state.user = null; state.collection = []; state.reservations = []; state.draft = null; state.comparison = null; state.currentId = ''; account();
    // Remove private UI immediately even if the following public refresh fails.
    state.decks = state.decks.filter(deck => deck.visibility === 'public'); await route(); await refresh(); await route(); toast('Voc� saiu da conta.');
  });
  if (action === 'quantity') {
    if (!requireUser()) return;
    const article = button.closest('article'); const input = $('[data-quantity]',article);
    if (!input.reportValidity()) return;
    const amount = Number(input.value);
    if (state.collectionTab === 'catalog' && state.collection.some(item => item.printId === id && item.condition && item.condition !== 'unspecified')) {
      toast('Esta impress�o possui lotes por condi��o. Ajuste cada lote em Minha cole��o.',true); return;
    }
    return busy(button, async () => { await api.setQuantity({printId:id,quantity:amount,...(button.dataset.condition ? {condition:button.dataset.condition} : {})}); const data = await api.collection(); state.collection = data.items || []; state.comparison = null; state.deckMetrics.clear(); renderCollection(); toast('Quantidade salva na sua cole��o.'); });
  }
  if (action === 'add-draft') {
    const card = cardById(id); const input = $('[data-quantity]',button.closest('article')); if (!input.reportValidity()) return;
    syncDraft(); const item = state.draft.items.find(item => item.playableId === card.playableId);
    if (item) item.quantity += Number(input.value); else state.draft.items.push({playableId:card.playableId,quantity:Number(input.value),preferredPrintId:card.id});
    state.validation = null; state.importErrors = []; renderEditor(); toast(`${card.name} adicionada ao rascunho.`); return;
  }
  if (action === 'remove-draft') { syncDraft(); state.draft.items.splice(Number(button.dataset.index),1); state.validation = null; renderEditor(); return; }
  if (action === 'validate') return busy(button, async () => { syncDraft(); const data = await api.validate(draftItems()); state.validation = data.validation; state.importErrors = []; renderEditor(); });
  if (action === 'reserve') return busy(button, async () => { await api.reserve(id,value === 'true'); state.comparison = null; state.deckMetrics.clear(); const data = await api.collection(); state.reservations = data.reservations || []; state.collection = data.items || []; syncDraft(); renderEditor(); toast(value === 'true' ? 'C�pias reservadas para o deck salvo.' : 'Reservas deste deck liberadas.'); });
  if (action === 'delete') { $('#confirm-delete').dataset.id = id; $('#confirm-dialog').showModal(); }
});
$('#confirm-delete').addEventListener('click', event => busy(event.currentTarget, async () => {
  await api.deleteDeck(event.currentTarget.dataset.id); $('#confirm-dialog').close(); state.draft = null; state.comparison = null;
  await refresh(); location.hash = '#decks'; toast('Deck exclu�do.');
}));
document.addEventListener('input', event => {
  if (event.target.id === 'editor-search') searchEditorCatalog(event.target.value);
  if (event.target.closest('#tournament-compare-form')) $('#tournament-comparison-results').replaceChildren();
  if (event.target.closest('#deck-form')) {
    syncDraft(); state.validation = null;
    const previousValidation = $('#deck-form .validation');
    if (previousValidation) previousValidation.remove();
    if (event.target.matches('[data-draft-index]')) $('.count').textContent = `${state.draft.items.reduce((sum,item) => sum + item.quantity,0)} / 60 cartas`;
    if (event.target.name === 'visibility') $('#deck-form button[type=submit]').textContent = event.target.value === 'public' ? 'Salvar e publicar' : 'Salvar deck';
  }
});
document.addEventListener('submit', async event => {
  const form = event.target; if (!form.id) return; event.preventDefault();
  const data = new FormData(form); const button = $('button[type=submit]',form) || $('button',form);
  if (form.id === 'tournament-compare-form') return busy(button, () => submitTournamentComparison(form, data));
  if (form.id === 'auth-form') {
    $('#auth-error').textContent = '';
    return busy(button, async () => {
      try {
        const result = await api.auth(authMode,{username:data.get('username'),password:data.get('password')}); state.user = result.user;
        $('#auth-dialog').close(); form.reset(); account(); await refresh(); await route(); toast('Sua conta est� pronta para jogar.');
      } catch (error) {
        if ($('#auth-dialog').open) $('#auth-error').textContent = errorText(error);
        else toast(errorText(error), true);
      }
    });
  }
  if (form.id === 'search-form') {
    state.query = data.get('q').trim(); state.set = data.get('set').trim();
    state.catalogVisible = 60;
    if (state.collectionTab === 'owned') { filterOwnedCatalog(); renderCatalogResults(); return; }
    searchCatalog(state.query,state.set); return;
  }
  if (form.id === 'deck-filters') return busy(button,async () => {
    state.archetype = data.get('archetype'); state.tournament = data.get('tournament'); state.sort = data.get('sort');
    if (state.sort !== 'name') {
      if (!requireUser()) return;
      $('#deck-results').innerHTML = loading('Comparando listas com sua cole��o.');
      const results = await Promise.allSettled(state.decks.map(async deck => { const result = await api.compare({targetDeckId:deck.id,mode:'preserve'}); state.deckMetrics.set(deck.id,result.summary); }));
      const failures = results.filter(result => result.status === 'rejected'); if (failures.length) toast(`${failures.length} listas n�o puderam ser comparadas. Elas aparecem sem estimativa.`,true);
    }
    renderDeckResults();
  });
  if (form.id === 'import-form') return busy(button, async () => {
    syncDraft(); const result = await api.importDeck(data.get('text'));
    if (result.errors?.length) {
      state.importErrors = result.errors; state.validation = result.validation;
      const text = data.get('text'); renderEditor(); $('#import-form textarea').value = text;
      toast('A importa��o tem erros. As cartas do rascunho foram mantidas.',true); return;
    }
    state.draft.items = result.items || []; state.validation = result.validation; state.importErrors = []; renderEditor(); toast('Lista importada para o rascunho. Revise a valida��o antes de salvar.');
  });
  if (form.id === 'deck-form') return busy(button, async () => {
    syncDraft(); const draft = state.draft;
    if (draft.visibility === 'public') {
      const result = await api.validate(draftItems()); state.validation = result.validation;
      if (!result.validation?.valid) { renderEditor(); toast('Resolva as pend�ncias antes de publicar. Voc� pode salvar como privado.',true); return; }
    }
    const result = await api.saveDeck(draft.id,{name:draft.name,archetype:draft.archetype,visibility:draft.visibility,formatId:'standard-br',items:draftItems()});
    state.draft = {...result.deck,savedVisibility:result.deck.visibility,items:result.deck.items || draft.items}; state.validation = result.validation; state.importErrors = [];
    await refresh();
    // replaceState avoids re-fetching the editor and discarding validation returned by save.
    history.replaceState(null,'',`#editor/${encodeURIComponent(state.draft.id)}`); renderEditor(); toast(draft.visibility === 'public' ? 'Deck salvo e publicado. O link p�blico est� dispon�vel abaixo.' : 'Rascunho privado salvo.');
  });
  if (form.id === 'compare-form') return busy(button, async () => {
    state.targetId = data.get('target'); state.currentId = data.get('current'); state.mode = data.get('mode');
    $('#comparison-results').innerHTML = loading('Calculando c�pias, reservas e cota��es.');
    try {
      const result = await api.compare({targetDeckId:state.targetId,...(state.currentId ? {currentDeckId:state.currentId} : {}),mode:state.mode});
      state.comparison = result;
      const root = $('#comparison-results'); if (root) root.innerHTML = comparisonHtml(result);
    } catch (error) {
      state.comparison = null;
      const root = $('#comparison-results'); if (root) root.innerHTML = empty('N�o foi poss�vel comparar',errorText(error));
    }
  });
  if (form.id === 'price-form') return busy(button, async () => {
    const input = String(data.get('amount')).replace(',','.'); const [whole, fraction=''] = input.split('.');
    const amountCents = Number(whole) * 100 + Number(fraction.padEnd(2,'0'));
    if (!/^\d+([.]\d{1,2})?$/.test(input) || !Number.isSafeInteger(amountCents)) { $('#price-error').textContent = 'Informe um valor em reais com at� duas casas decimais.'; return; }
    if (data.get('flow') === 'liga' && data.get('provider') !== LIGA_PROVIDER) { $('#price-error').textContent = 'O provedor da m\u00e9dia deve permanecer identificado como Liga Pok\u00e9mon.'; return; }
    let quotedAt; try { quotedAt = localDateTimeToIso(data.get('quotedAt')); } catch (error) { $('#price-error').textContent = error.message; return; }
    try {
      await api.price({printId:data.get('printId'),amountCents,currency:'BRL',provider:data.get('provider').trim(),quotedAt,sourceUrl:data.get('sourceUrl').trim(),condition:data.get('condition')});
      $('#price-dialog').close(); state.deckMetrics.clear(); state.comparison = null;
      if (location.hash === '#compare') renderCompare(); toast('Cota��o manual salva. Compare novamente para atualizar a estimativa.');
    } catch (error) { $('#price-error').textContent = errorText(error); }
  });
});
window.addEventListener('hashchange',route);
// Broken provider images fall back locally; never fabricate card artwork.
document.addEventListener('error', event => {
  const image = event.target;
  if (image.tagName !== 'IMG') return;
  if (image.hasAttribute('data-tournament-image')) {
    image.hidden = true;
    image.nextElementSibling.hidden = false;
    return;
  }
  const wrapper = image.parentElement;
  image.remove();
  wrapper.innerHTML = '<span class="card-placeholder" aria-hidden="true">?</span><span class="art-label">IMAGEM TCGDEX INDISPON�VEL</span>';
}, true);
async function start() {
  account(); $('#main').innerHTML = loading('Preparando sua mesa.');
  try {
    const sharedDeckId = new URLSearchParams(location.search).get('deck');
    if (!location.hash && sharedDeckId) history.replaceState(null, '', `#deck/${encodeURIComponent(sharedDeckId)}`);
    try { const data = await api.me(); state.user = data.user; } catch (error) { if (error.status !== 401) throw error; }
    account(); await refresh(); await route();
  } catch (error) { $('#main').innerHTML = empty('N�o foi poss�vel carregar sua mesa',errorText(error),'<button class="button" data-action="retry">Tentar novamente</button>'); }
}
start();

