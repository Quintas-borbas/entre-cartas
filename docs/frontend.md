# Entrega frontend - 2026-11-29

Interface implementada em portugu�s, sem build nem depend�ncias de produ��o, em `web/index.html`, `web/styles.css`, `web/app.js` e `web/favicon.svg`. Marca visual Entre Cartas, navega��o por Cole��o / Decks / Comparar, layout responsivo, formul�rios rotulados, foco vis�vel, atalho para conte�do e di�logos nativos com Escape. Estados de carregamento, vazio, erro e confirma��o de salvamento.

## Fluxos entregues

- Registro/login/logout por cookie same-origin. Credenciais n�o s�o guardadas em localStorage; identidade n�o � enviada pelo cliente. Dados privados removidos da tela ao sair.
- Cat�logo com imagens verificadas ou placeholder neutro, variantes, fonte, legalidade pendente/ilegal/legal e cobertura amostral. Busca local por nome, n�mero e expans�o sobre o cat�logo da API.
- Cole��o: quantidades inteiras obrigat�rias por impress�o. Lotes existentes por condi��o editados separadamente; cat�logo orienta a usar Minha cole��o quando h� lotes espec�ficos. Reservas de cada lote ficam vis�veis.
- Decks por origem, autoria, torneio/data/coloca��o/fonte quando presentes; filtros de arqu�tipo/torneio. Ordena��o por faltantes ou custo completo usa reservas salvas, sem reutilizar silenciosamente o deck atual de uma simula��o. Custo incompleto fica ao final.
- Editor por identidade jog�vel, contagem de 60, importa��o de texto com erros por linha e ambiguidade expl�cita. Importa��o com erro mant�m as cartas do rascunho. Adi��o por impress�o real da amostra; nenhuma lista ou pre�o embutido.
- Rascunho privado pode salvar pend�ncias. Publica��o exige valida��o pr�via e autoriza��o final do servidor. Link p�blico s� aparece ap�s publica��o salva, n�o ao selecionar a op��o. URL `/#deck/<id>` e compatibilidade com `/?deck=<id>`, sempre consultando GET /decks/:id.
- Reserva/libera��o expl�cita do deck salvo, estado obtido de collection.reservations e erros do servidor. Excluir tem confirma��o no pr�prio produto.
- Compara��o: alvo/atual, preservar/desmontar, necess�rias/possu�das/reservadas/dispon�veis/faltantes, pre�o e subtotal, provedor/data/impress�o/fonte e equival�ncias. Valida��o da lista aparece separada da completude da cota��o. `excludedOwned`, quando fornecido, explica c�pias indispon�veis por legalidade.
- Cota��es manuais privadas em BRL por impress�o, centavos sem arredondamento por ponto flutuante, provedor/data obrigat�rios, URL/condi��o opcionais. Cota��o ausente � "Sem cota��o"; total parcial identifica c�pias e identidades sem pre�o.

Adaptador HTTP concentrado em `api` no in�cio de app.js. Dados externos escapados antes de entrar em HTML; links aceitam somente HTTP(S), com noopener/noreferrer. Nenhum estilo/script inline necess�rio; CSP do servidor permanece intacta.

## Verifica��o executada

1. `python -m unittest discover -s tests -v`: **68 testes passaram**, 22,759 s. Tentativa inicial no sandbox falhou por permiss�es Windows em diret�rios tempor�rios; repeti��o fora do sandbox foi autorizada e passou. N�o alterei testes/backend/dados de outro papel.
2. `web/tests/review.cjs`: **6 verifica��es passaram**, executadas pelo runtime Node do node_repl (Node n�o est� no PATH do PowerShell). Inclui compila��o de app.js, pre�o ausente/zero, rejei��o de URLs execut�veis, escaping, details.validation, IDs est�ticos e renderiza��o de compara��o com legalidade pendente. Fixtures sint�ticas s� dentro do teste.
3. Chrome nativo, servidor real em `127.0.0.1:8017` com `TCG_DB_PATH=:memory:`: cadastro de conta descart�vel, grava��o de tr�s c�pias e releitura ap�s refresh, cota��o manual de teste identificada como QA, erro de importa��o inexistente e amb�gua, adi��o de quatro Eevee, salvamento privado com pend�ncias, bloqueio da publica��o inv�lida, busca sem resultados, compara��o sem pre�o, erro espec�fico ao preservar deck indispon�vel e sucesso da simula��o de desmontagem com valida��o vis�vel.
4. Inspe��o visual desktop e emula��o **390 � 844**: cole��o e compara��o, controles empilhados, grade responsiva, tabela com rolagem horizontal. Aba de teste fechada e servidor em mem�ria encerrado ao concluir; o banco padr�o n�o foi usado.

## Limites reais da entrega

O cat�logo atual tem 9 impress�es EN / 7 identidades e todas as legalidades est�o pendentes. N�o h� lista de torneio integralmente verificada. Logo, publicar uma lista real v�lida, reservar c�pias legais e obter uma estimativa completa com essa amostra permanecem limitados pelos dados; a UI comunica as pend�ncias. Casos positivos de publica��o/revoga��o e reservas foram exercitados pelos testes de API com fixtures sint�ticas, n�o alegados como fluxo manual com cartas reais. N�o houve revis�o de leitor de tela nem automa��o de todos os controles em celular.

Colis�o inicial entre duas inst�ncias frontend foi resolvida: segunda inst�ncia passou a revis�o e deixou web/tests/review.cjs; esta inst�ncia unificou o shell HTML/CSS com app.js e fez QA no Chrome. Coordena��o Herdr bloqueada pelo pipe Windows; detalhes em docs/trocas/frontend.md.

## Follow-up: registro manual da m�dia da Liga Pok�mon

O modal de pre�os agora distingue cota��o manual gen�rica e m�dia do marketplace da Liga Pok�mon. O fluxo da Liga fixa o provider exato documentado em `docs/trocas/backend.md`, n�o cria liga��o externa adivinhada, exige que a pessoa cole a URL exata da carta e mostra previamente nome/impress�o, idioma e acabamento do cat�logo curado. A pessoa informa o valor vis�vel e condi��o; a sele��o inicial � `unspecified` ("n�o especificada na fonte"), sem presumir NM. O instante � capturado com `datetime-local` e enviado como ISO UTC com hora, preservando o offset local. A compara��o passa a identificar a condi��o, provider, URL, idioma e acabamento que acompanham a cota��o. O formul�rio n�o afirma que o idioma foi usado para filtrar a m�dia.

Nenhuma requisi��o de cota��o foi enviada nem pre�o ou URL de carta foram inventados. O provider serve para identificar o m�todo de registro, n�o para certificar origem, parceria ou conte�do da URL; a API s� armazena autodeclara��o privada. O motor mant�m as regras atuais de pre�o eleg�vel e total parcial, sem m�dia agregada entre impress�es diferentes.

N�o executei a su�te neste follow-up. A revis�o est�tica de `web/tests/review.cjs` cobre contrato do provider, campos obrigat�rios, convers�o de instante e apresenta��o da condi��o; revisor/gerente pode executar com runtime Node dispon�vel. O texto de plano, status de QA e poss�veis diverg�ncias est�o tamb�m em `docs/trocas/frontend.md`.


## Follow-up: m�dia manual da Liga Pok�mon

O fluxo adicional est� implementado em `web/`: provider fixo conforme `docs/trocas/backend.md`, URL exata digitada, data e hora local com envio ISO UTC, condi��o incluindo `unspecified`, indica��o da impress�o, idioma e acabamento. A compara��o exibe condi��o e metadados da impress�o dispon�veis no cat�logo. A interface esclarece que a condi��o inicial n�o presume NM e que idioma pode n�o ser discriminado pela m�dia. Nenhum pre�o ou link de busca foi criado. A API n�o foi alterada.

Verifica��o deste follow-up: inspe��o est�tica dos campos e payload. O `node` n�o est� no PATH; no node_repl, executar subprocesso retornou `spawnSync node ENOENT` e carregar `review.cjs` com `Function` foi bloqueado pelo runtime (`Code generation from strings disallowed`). Portanto os testes n�o foram executados. N�o houve QA visual nesta continua��o.


## Cat�logo amplo: busca sob demanda, lotes e imagens

`refresh()` deixou de requisitar o cat�logo inteiro. A tela da cole��o inicia com instrucao de busca; ao enviar o formul�rio, chama `GET /catalog?q=<termo>`. O servico atual procura subcadeia em nome, codigo/nome da expans�o, n�mero e ID. A resposta filtrada fica em mem�ria na sessao. O filtro de expans�o aceita fragmento localmente sobre a resposta, pois `set` no contrato atual exige codigo exato.

Cat�logo, cole��o e editor renderizam no m�ximo 60 cards por lote. O botao Mostrar mais revela os pr�ximos 60; contador acessivel informa quantos itens aparecem dentre os resultados retornados. O editor consulta a API a partir de dois caracteres, com debounce de 250 ms e token de sequ�ncia para ignorar respostas antigas. Minha cole��o busca sob demanda apenas os IDs de impressoes possuidas ainda n�o carregados, com no m�ximo quatro chamadas concorrentes; a API v1 n�o oferece busca em lote por ID. Falhas ou IDs ausentes deixam aviso explicito de cole��o incompleta.

A API atual n�o tem pagina��o: busca ampla ainda pode transferir muitas correspond�ncias e mante-las em mem�ria, embora somente 60 cards por vez entrem no DOM. Para crescimento futuro, avaliar cursor e limite na API; o cliente n�o presume cursor nem total paginado.

Imagens usam somente `imageUrl` recebido no registro do cat�logo quando HTTPS e host exatamente `assets.tcgdex.net`. O frontend n�o monta URLs a partir de set, n�mero ou ID. Sem `imageUrl` oficial ou quando a imagem falha, aparece IMAGEM TCGDEX INDISPONIVEL. Na amostra ativa, dois registros de variante referenciam a mesma URL oficial confirmada e os outros sete n�o tem `imageUrl`. O cache local contem alguns campos TCGdex `image` sem sufixo de tamanho; n�o foram convertidos em URL nem usados para inferir imagens.

Nao executei testes nesta tarefa, conforme orienta��o do gerente. Fiz revisao manual do fluxo e do contrato; n�o houve QA visual.

## D012 - Exemplos de torneio

O item "Exemplos de torneio" abre `/#tournaments`. Cada lista tem detalhe em
`/#tournaments/<id>` com fontes distintas para o evento e a composi��o, data,
coloca��o, jogador e formato quando informados. A composi��o preserva a ordem
e as quantidades da fonte, com estado de mapeamento e legalidade por linha.
O adaptador em `web/app.js` usa as tr�s rotas `/api/v1/deck-examples`, com os
envelopes acordados em `docs/API.md` e `docs/trocas/frontend.md`.

A leitura � p�blica. A compara��o exige sess�o e permite selecionar o deck
atual e simular preserva��o ou desmontagem. O resultado separa as faltas
conhecidas das c�pias sem correspond�ncia e mostra necess�rias, possu�das,
reservadas, dispon�veis e faltantes por identidade mapeada. Com zero c�pias
mapeadas, a UI informa que ainda n�o h� faltas calcul�veis. O c�lculo usa
disponibilidade f�sica, e a legalidade segue no detalhe. A tela de refer�ncia
e o resultado s�o apresentados sem pre�os.

### Verifica��o da D012

- `node --check web/app.js` e `node web/tests/review.cjs`, com o execut�vel do
  runtime local do Codex. Sintaxe aprovada e **12 verifica��es passaram**.
  Os casos D012 cobrem rota pr�pria, �ndice vazio, leitura sem sess�o, 25
  linhas/60 cartas, fonte/evento/data/coloca��o, mapeamento independente da
  legalidade, os dois modos, cobertura parcial e zero c�pias mapeadas. Os
  exemplos sint�ticos usados pela verifica��o de renderiza��o ficam no teste.
  Os asserts legados do formul�rio Liga passaram a ler o HTML que cont�m os
  campos est�ticos.
- `python -m unittest discover -s tests -v` - **107 testes passaram**. A
  primeira tentativa no sandbox encontrou erros de diret�rios tempor�rios no
  Windows. A execu��o fora do sandbox concluiu com `OK` e incluiu os testes
  HTTP de autentica��o, cobertura e reservas da D012. Uma execu��o isolada
  confirmou `WinError 5` ao criar a subpasta `data` em `var/test-tmp` no
  sandbox e durante a remo��o autom�tica do diret�rio provis�rio.
- `python -B -m app.server --port 8027 --db-path :memory:` e requisi��es locais
  via `urllib.request`. O �ndice e o detalhe p�blicos retornaram a refer�ncia
  Limitless 31359, com 25 linhas, 60 cartas, 4 c�pias mapeadas, 56 pendentes,
  data de 20/11/2026 e 1� lugar. `/decks` retornou vazio. Exemplo ausente deu
  404 e compara��o sem sess�o deu 401. Com tr�s c�pias de Buddy-Buddy Poffin
  na cole��o de QA, o resultado informou uma falta conhecida e 56 c�pias sem
  correspond�ncia, sem campos de pre�o. Preservar o rascunho retornou 409,
  desmontar retornou 200 e a cole��o permaneceu igual. Logout restaurou o
  401. O servidor de QA foi encerrado ao fim.
- A revis�o visual em Chrome ficou pendente. O host de automa��o de navegador
  estava indispon�vel e o controle nativo detectou entrada do usu�rio antes
  de abrir a aba de QA. Layout efetivo em celular, percurso por teclado e
  leitor de tela seguem sem verifica��o manual. A reserva positiva com o
  cat�logo ativo segue limitada pela legalidade pendente. Os casos positivos
  de reserva foram exercitados na su�te Python com fixtures de teste.

Entrega restrita a `web/` e aos relat�rios do frontend. Contagens e v�nculos
s�o recebidos do backend e podem mudar com a vers�o ativa do cat�logo.

## D012 - Capa do deck e composi��o visual

O �ndice mostra a carta principal retornada em `coverCard`, com nome do deck,
evento, data, coloca��o, jogador, fonte e cobertura. A composi��o aparece
logo ap�s os dados do deck. A grade mant�m a ordem da fonte, uma c�lula por
linha, com imagem, quantidade, conjunto/n�mero, link da carta e estados de
mapeamento e legalidade. Um bot�o no detalhe leva direto � compara��o.

As capas e linhas usam URLs HTTPS verificadas e serializadas pela API. As
imagens t�m carregamento sob demanda e espa�o proporcional � carta. URL
ausente, inv�lida ou falha de carregamento mostra "Imagem indispon�vel",
preservando quantidade e dados da linha. As imagens ilustram as refer�ncias
da fonte. O fluxo mant�m faltas conhecidas e c�pias sem correspond�ncia em
campos distintos, com os modos preservar e desmontar e sem pre�os.

### QA da camada visual

- `node --check web/app.js` passou. `node web/tests/review.cjs` passou as
  **14 verifica��es**, incluindo capa com imagem, capa nula, URL inv�lida,
  imagem com mapeamento pendente, quantidade, links e cobertura parcial.
- `python -B -m app.server --port 8027 --db-path :memory:` com Chrome headless
  em perfil descart�vel. O �ndice real exibiu 12 decks com 12 capas. O detalhe
  31359 manteve 25 linhas, 60 c�pias, 25 URLs de imagem e legalidade pendente
  nas 25 linhas. As capturas foram revisadas ap�s a arte carregar. A grade teve
  sete colunas a 1365 � 900 e duas a 390 � 844, sem rolagem horizontal da p�gina.
  O snapshot consultado cont�m 295 linhas com URL de imagem nas 12 listas.
- No mesmo navegador, a a��o de comparar levou o foco ao formul�rio, e os
  modos preservar e desmontar mostraram faltas conhecidas e pend�ncias
  separadas, sem valores. Uma fixture no navegador verificou imagem carregada,
  falha de rede simulada e URL nula. Os dois fallbacks preservaram os dados da
  carta. A fixture e a conta de QA foram descart�veis.
- `python -m unittest discover -s tests -v` passou **112 testes** em 40,829 s.
  Na primeira execu��o, uma expectativa antiga do teste de aceite exigia uma
  �nica lista. A su�te passou depois que o gerente atualizou o aceite para
  as 12 listas e suas capas.

O QA visual foi feito em Chromium desktop e em viewport m�vel emulado.
O teste automatizado cobriu a a��o de foco; leitor de tela e aparelho f�sico
ficaram fora da verifica��o.

