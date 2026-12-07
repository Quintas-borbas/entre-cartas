/* Revis�o independente do frontend. Fixtures abaixo s�o SINT�TICAS, s� para testes.
   Sem depend�ncias: node web/tests/review.cjs. N�o publica dados em data/ ou var/. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(path.join(__dirname, '..', 'app.js'), 'utf8');
new vm.Script(source);
const context = vm.createContext({URL, Intl, Date, Map, Set, console});
const boundary = source.indexOf("document.addEventListener('click'");
assert.ok(boundary > 0, 'Localizar a fronteira entre fun��es de UI e eventos');
vm.runInContext(source.slice(0, boundary), context);
const run = code => vm.runInContext(code, context);
let checks = 0;
function check(name, test) { test(); checks++; console.log('OK', name); }
check('pre�o ausente permanece sem cota��o', () => {
  assert.equal(run('money(null)'), 'Sem cota��o');
  assert.equal(run('money(undefined)'), 'Sem cota��o');
  assert.match(run('money(0)'), /0,00/);
  assert.match(run('money(800)'), /8,00/);
});
check('data e hora local viram instante ISO com offset aplicado', () => {
  const iso = run("localDateTimeToIso('2026-11-29T09:30')");
  assert.match(iso, /^2026-11-29T\d{2}:30:00\.000Z$/);
  assert.throws(() => run("localDateTimeToIso('')"), /data e a hora/);
  assert.throws(() => run("localDateTimeToIso('2026-02-30T09:30')"), /Data ou hora local inv�lida/);
  assert.equal(run('LIGA_PROVIDER'), 'Liga Pok�mon - m�dia de venda no marketplace (informada manualmente)');
});
check('links de fonte rejeitam URLs execut�veis', () => {
  assert.equal(run("safeUrl('javascript:alert(1)')"), '');
  assert.equal(run("safeUrl('data:text/html,test')"), '');
  assert.match(run("sourceLink('https://example.test/fonte', 'Fonte')"), /rel="noopener noreferrer"/);
});
check('dados da API s�o escapados no HTML', () => {
  assert.equal(run("esc('<img src=x onerror=alert(1)>')"), '&lt;img src=x onerror=alert(1)&gt;');
});
check('erros 422 mostram as pend�ncias da valida��o', () => {
  assert.match(run("errorText({message:'Publica��o rejeitada',details:{validation:{errors:[{message:'Legalidade pendente'}]}}})"), /Legalidade pendente/);
});
check('shell HTML oferece os elementos est�ticos usados pelo JS', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
  const ids = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]));
  for (const id of ['main','notice','account','auth-dialog','auth-form','auth-title','auth-toggle','auth-error','price-dialog','price-form','price-card','price-error','price-provenance-note','confirm-dialog','confirm-delete']) {
    assert.ok(ids.has(id), `HTML precisa do elemento #${id} para inicializar a UI`);
  }
});
check('compara��o parcial preserva falta de pre�o e proveni�ncia', () => {
  const result = run(`comparisonHtml({
    mode:'preserve',
    validation:{valid:false,errors:[{code:'TEST_ONLY_UNKNOWN',message:'LEGALIDADE PENDENTE TESTE'}],warnings:[]},
    summary:{missingCopies:3,knownCostCents:0,unpricedCopies:3,unpricedItems:1,complete:false},
    rows:[{playableId:'test-only:synthetic',name:'<carta de teste>',required:4,owned:3,reserved:2,available:1,missing:3,unitPriceCents:null,subtotalCents:null,priceSource:null,equivalenceNotes:['Regra <teste>']}]})`);
  assert.match(result, /Estimativa incompleta/);
  assert.match(result, /Sem cota��o/);
  assert.match(result, /&lt;carta de teste&gt;/);
  assert.match(result, /Regra &lt;teste&gt;/);
  assert.match(result, /LEGALIDADE PENDENTE TESTE/, 'Valida��o da lista deve aparecer mesmo quando custos s�o calcul�veis');
});
check('m�dia da Liga usa provider fixo, URL exata e instante com fuso', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
  assert.match(source, /const LIGA_PROVIDER = 'Liga Pok�mon - m�dia de venda no marketplace \(informada manualmente\)'/);
  assert.match(html, /name="sourceUrl" type="url" required/);
  assert.match(html, /name="quotedAt" type="datetime-local"/);
  assert.match(html, /name="condition" required/);
  assert.match(source, /Cole a URL exata da carta/);
  assert.match(source, /priceSource\.condition/);
});
run(`const syntheticExample = {
  id:'test-only:example', name:'Exemplo sint�tico <teste>', sourceName:'Fonte de teste',
  sourceUrl:'https://example.test/list', player:'Jogador sint�tico',
  tournament:{name:'Evento sint�tico',date:'2026-11-20',placement:1,url:'https://example.test/event'},
  listedCopies:60, matchedCopies:4, unmappedCopies:56, coverageComplete:false,
  items:Array.from({length:25},(_,index) => ({
    sourceName:'Refer�ncia sint�tica '+index, setCode:'TEST', number:'0'+index,
    sourceCardUrl:'https://example.test/card/'+index,
    imageUrl:index === 1 ? 'https://example.test/card-art.webp' : null,
    quantity:index < 12 ? (index < 2 ? 4 : 3) : (index < 21 ? 2 : 1),
    mappingStatus:index === 0 ? 'matched' : 'pending', legalityStatus:'unknown'
  }))
};
const syntheticRow = {name:'Refer�ncia sint�tica 0',required:4,owned:3,reserved:2,available:1,missing:3};`);
check('exemplos p�blicos ficam em rota pr�pria e podem estar vazios', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
  assert.match(html, /href="#tournaments" data-nav="tournaments"/);
  assert.match(run('tournamentListHtml([])'), /Nenhum exemplo dispon�vel/);
  const list = run('tournamentListHtml([syntheticExample])');
  assert.match(list, /#tournaments\/test-only%3Aexample/);
  assert.match(list, /Cobertura parcial de mapeamento/);
  assert.doesNotMatch(list, /#deck\/|#editor|R\$|Cota��o/);
  assert.match(run("tournamentCompareForm('test-only:example')"), /Entrar ou criar conta/);
});
check('a composi��o preserva as 25 linhas e suas fontes, com legalidade independente', () => {
  const overview = run('tournamentDetailHtml(syntheticExample)');
  assert.match(overview, /25 linhas � 60 cartas/);
  assert.match(overview, /20\/11\/2026/);
  assert.match(overview, /1� lugar/);
  assert.match(overview, /Jogador sint�tico/);
  assert.ok(overview.includes('https://example.test/list') && overview.includes('https://example.test/event'));
  const output = run('tournamentItemsHtml(syntheticExample.items)');
  assert.equal((output.match(/<li class="tournament-print">/g) || []).length, 25);
  assert.equal((output.match(/class="tournament-quantity"/g) || []).length, 25);
  assert.match(output, />4 c�pias</);
  assert.ok(output.indexOf('card/0') < output.indexOf('card/24'));
  assert.equal((output.match(/Sem correspond�ncia/g) || []).length, 24);
  assert.equal((output.match(/Legalidade pendente/g) || []).length, 25);
  assert.match(output, /card\/0[\s\S]*?Mapeada[\s\S]*?Legalidade pendente/);
  assert.match(run("tournamentProvenance({tournament:{placement:'Top 8'}})"), /Top 8<\/dd>/);
});
check('capa e grade usam as URLs fornecidas, inclusive em carta ainda n�o mapeada', () => {
  const cover = run('tournamentListHtml([{...syntheticExample,coverCard:syntheticExample.items[1]}])');
  assert.match(cover, /class="tournament-cover"[\s\S]*?src="https:\/\/example.test\/card-art.webp"/);
  assert.match(cover, /<figcaption><a href="https:\/\/example.test\/card\/1"/);
  assert.match(cover, /loading="lazy" decoding="async" referrerpolicy="no-referrer"/);
  assert.match(cover, /class="tournament-art-placeholder" hidden/);
  const item = run('tournamentItemsHtml([syntheticExample.items[1]])');
  assert.match(item, /src="https:\/\/example.test\/card-art.webp"[\s\S]*?Sem correspond�ncia[\s\S]*?Legalidade pendente/);
});
check('capa e linha sem arte preservam a composi��o com placeholder', () => {
  const cover = run('tournamentListHtml([{...syntheticExample,coverCard:null}])');
  assert.match(cover, /Imagem indispon�vel/);
  assert.doesNotMatch(cover, /<img/);
  for (const imageUrl of [null,'http://example.test/x','https://user:pass@example.test/x','javascript:alert(1)','/art.webp']) {
    const item = run(`tournamentItemsHtml([{...syntheticExample.items[0],imageUrl:${JSON.stringify(imageUrl)}}])`);
    assert.doesNotMatch(item, /<img/);
    assert.match(item, /class="tournament-art-placeholder"><[\s\S]*?Imagem indispon�vel[\s\S]*?4 c�pias/);
    assert.match(item, /https:\/\/example.test\/card\/0/);
  }
});
check('as faltas parciais e as c�pias n�o mapeadas aparecem separadamente', () => {
  const output = run(`tournamentComparisonHtml({rows:[syntheticRow],mode:'preserve',
    summary:{listedCopies:60,matchedCopies:4,unmappedCopies:56,knownMissingCopies:3,coverageComplete:false}})`);
  assert.match(output, /Faltas conhecidas nas cartas mapeadas<\/dt><dd>3/);
  assert.match(output, /C�pias sem correspond�ncia<\/dt><dd>56/);
  assert.match(output, /<td>4<\/td><td>3<\/td>\s*<td>2<\/td><td>1<\/td><td class="missing">3/);
  assert.match(output, /Cobertura parcial/);
  assert.match(output, /Manter meu deck montado/);
  assert.doesNotMatch(output, /R\$|Cota��o|Subtotal|para completar o deck/);
  const dismantled = run(`tournamentComparisonHtml({rows:[{...syntheticRow,reserved:0,available:3,missing:1}],mode:'dismantle',
    summary:{listedCopies:60,matchedCopies:4,unmappedCopies:56,knownMissingCopies:1,coverageComplete:false}})`);
  assert.match(dismantled, /Desmontar meu deck atual/);
  assert.match(dismantled, /Faltas conhecidas nas cartas mapeadas<\/dt><dd>1/);
});
check('zero faltas entre mapeadas � diferente de nenhuma falta calcul�vel', () => {
  const noMapping = run(`tournamentComparisonHtml({rows:[],mode:'preserve',
    summary:{listedCopies:60,matchedCopies:0,unmappedCopies:60,knownMissingCopies:0,coverageComplete:false}})`);
  assert.match(noMapping, /Faltas conhecidas nas cartas mapeadas<\/dt><dd>-/);
  assert.match(noMapping, /Ainda n�o h� faltas calcul�veis/);
  const complete = run(`tournamentComparisonHtml({rows:[{...syntheticRow,owned:4,reserved:0,available:4,missing:0}],mode:'dismantle',
    summary:{listedCopies:4,matchedCopies:4,unmappedCopies:0,knownMissingCopies:0,coverageComplete:true}})`);
  assert.match(complete, /Faltas conhecidas nas cartas mapeadas<\/dt><dd>0/);
  assert.match(complete, /Todas as c�pias da lista t�m uma identidade mapeada/);
});
console.log(`${checks} verifica��es aprovadas.`);

