# Backend - entrega e verifica��o

Entrega local implementada em app/, sem depend�ncias externas. Inicializa��o:
`python -m app.server --port 8000`. Bind padr�o 127.0.0.1. SQLite em
var/tcg.sqlite3, alternativo por TCG_DB_PATH/--db-path; ingest�o por
TCG_DATA_DIR/--data-dir. A colis�o de inst�ncias foi encerrada pelo gerente;
dom�nio, servi�o e servidor agora importam e usam somente app/schema.sql.
app/db.py centraliza a abertura desse esquema �nico.

## Implementado

- Usu�rios persistentes; PBKDF2-SHA256 com salt aleat�rio e 600000 itera��es;
  sess�es opacas de sete dias, somente hash no banco, cookie HttpOnly/SameSite;
  logout revoga sess�o. Identidade e autoria nunca v�m de userId do cliente.
- Cole��o por impress�o/condi��o, decks comunit�rios privados/p�blicos,
  leitura e altera��o autorizadas no servidor e revoga��o imediata da URL p�blica.
- Identidades distintas separadas; limite compartilhado por copyLimitKey;
  60 cartas e ao menos um Pok�mon B�sico confirmado por category+isBasic.
  specialRules configur�vel por key/limit/sourceUrl; regra sem fonte � pend�ncia.
- Importa��o textual com erros por linha; acabamento/idioma amb�guo exige
  printId expl�cito. N�o salva automaticamente. Rascunhos privados com pend�ncias
  s�o permitidos; publicar exige valida��o sem pend�ncias.
- Reservas concretas por lote, determin�sticas e at�micas com BEGIN IMMEDIATE.
  N�o sobrealoca e n�o reduz cole��o abaixo do reservado. Editar cartas/formato
  de deck reservado exige liberar reserva; excluir deck libera suas reservas.
- Compara��o sem muta��o: preservar reserva virtualmente o atual quando preciso;
  desmontar libera apenas o atual e mant�m todas as demais reservas. Impress�es
  sem legalidade confirmada s�o exclu�das das c�pias eleg�veis e aparecem em
  excludedOwned. A valida��o da lista acompanha o resultado.
- Cota��es manuais privadas BRL com fonte/provedor/data/condi��o. Usa a mais
  recente por impress�o/condi��o e a menor entre impress�es legais equivalentes.
  Pre�o ausente � null; resumo separa custo conhecido e c�pias sem cota��o.
- Ingest�o local com auditoria imports, valida��o de metadados/IDs e rollback
  de arquivo inv�lido; mant�m vers�o anterior e diagn�stico pendingImports.
  Sem arquivos e com banco novo, inicia vazio. Sem seed de pre�os.
- HTTP JSON com limites de corpo e erros controlados; valida Host/Origin,
  Content-Type, travessia de diret�rio, CSP e cache privado. Somente web/ � servido.

## Verifica��es executadas nesta retomada

`python -m unittest discover -s tests -v`: **68 testes passaram**, em 21,732 s.
Composi��o: 15 de API HTTP, 12 de dom�nio, 19 do cat�logo e 22 do importador de
decks. Testes backend usam tempor�rios em var/test-tmp; fixtures sint�ticas e
pre�o 800 centavos existem somente nos testes.

Inclui 4 exigidas/3 possu�das/2 reservadas  3 faltantes/2400 centavos preservar,
1 faltante/800 desmontar; segundo deck permanece reservado; compara��o n�o grava;
duas requisi��es e duas conex�es independentes n�o sobrealocam; falha de reserva
preserva estado anterior; cole��o abaixo do reservado � rejeitada; variantes,
identidades com mesmo nome, legalidade pendente, 59/61 cartas, energias b�sicas,
Pok�mon B�sico, regras especiais, JSON/IDs/quantidades inv�lidos, privacidade,
publica��o revogada, cota��es privadas, persist�ncia e recarga inv�lida.

`python -m app.server --help` executado com sucesso. Smoke de Service(':memory:')
com dados reais retornou health ok, 9 impress�es, zero decks e nenhuma falha de
ingest�o. N�o executei revis�o visual de navegador ou QA de frontend.

## Integra��o e limita��es

Factory para aceite do gerente em `app.server.create_server(port=0, db_path=...,
data_dir=..., web_dir=...)`; consultar server.server_port. Iniciar serve_forever
em thread; encerrar com shutdown(), server_close(), server.service.close().
LocalServer tamb�m aceita db_path/data_dir. Nenhum teste exige editar data/.

API final documentada em docs/API.md; comunica��o registrada em
 docs/trocas/backend.md. Herdr send/ls negado pelo pipe Windows nesta execu��o;
usado canal alternativo de arquivos conforme AGENTS.md, sem for�ar acesso.

A amostra real continua com todas as legalidades unknown, sem listas competitivas
verificadas e sem provedor BRL licenciado. Portanto seus rascunhos podem ser salvos,
mas a publica��o/reserva n�o � autorizada enquanto a legalidade estiver pendente.
O campo isBasic precisa estar no cat�logo; aus�ncia bloqueia publica��o quando
nenhum outro B�sico foi confirmado. Backend n�o modifica data/ de pesquisadores.
Cota��es manuais s�o informadas pelo usu�rio, n�o pre�os de mercado certificados.
N�o foram criados subagentes, commits, servi�os pagos ou publica��es.

## Follow-up de pre�os - Liga Pok�mon (somente proposta)

Avalia��o e fluxo completos em docs/trocas/backend.md, se��o de 2026-11-29 sobre
Liga Pok�mon. API p�blica/documentada, gratuidade e autoriza��o de uso n�o foram
comprovadas. P�ginas oficiais retornaram 403 nesta ferramenta; isso n�o demonstra
inexist�ncia de API nem permite inferir o conte�do dos termos.

Complemento recebido de t7: a inspe��o direta do gerente confirmou "Pre�o M�dio
de Venda no Marketplace" por acabamento e, separadamente, "Vendas nos �ltimos
3 meses" com atualiza��o di�ria. O registro manual pode usar a m�dia unit�ria
vis�vel na linha do acabamento correto, com provider exatamente "Liga Pok�mon -
m�dia de venda no marketplace (informada manualmente)", printId, URL da carta
exata, condi��o e instante ISO 8601 com fuso. N�o substituir por oferta individual,
misturar as duas se��es ou presumir condi��o/idioma n�o discriminados na m�dia.
Payload v1 j� aceita os campos; a orienta��o ao frontend est� no arquivo de trocas.
Sem m�dia calculada pelo app, scrape, requisi��es autom�ticas, contrata��o ou
altera��o de legalidade. A evid�ncia da p�gina foi fornecida pelo gerente;
esta inst�ncia n�o capturou pre�os nem certificou a metodologia da m�dia.
app/ continuou congelado, nenhum pre�o foi gravado e testes n�o foram repetidos.

## D012 - compara��o de refer�ncias de torneio (2026-11-30)

Implementados `GET /deck-examples`, `GET /deck-examples/:id` e
`POST /deck-examples/:id/compare`, sob `/api/v1`. O arquivo de exemplos �
lido sob demanda e o POST usa a cole��o da sess�o. O c�lculo agrupa por
identidade mapeada e usa a mesma simula��o de reservas de `/compare`.
A compara��o D012 mede disponibilidade f�sica, inclui a legalidade de origem
no detalhe e omite pre�os. O contrato foi alinhado com pesquisa de decks
e frontend pelo Herdr e registrado nos arquivos de troca.
[API](API.md) � [Trocas do backend](trocas/backend.md)

Verifica��es executadas:

- `python -m unittest discover -s tests -p test_domain.py -v` passou em
  12 testes.
- `python -m unittest discover -s tests -p test_api.py -v` passou em 19
  testes, incluindo quatro novos testes HTTP com fixtures sint�ticas
  isoladas. Eles cobrem origem e ordem das linhas, v�nculo ausente no
  cat�logo, coberturas zero/parcial/completa, atualiza��o do arquivo,
  autentica��o e cole��o isoladas, agrupamento por identidade, aloca��o
  virtual, preserva��o das demais reservas e aus�ncia de muta��o.
- Smoke de servi�o com `Service(':memory:')` e o arquivo real do
  pesquisador-decks. A ocorr�ncia `limitless:31359:574` trouxe 25 linhas e
  60 c�pias. No cat�logo ativo consultado, 4 estavam mapeadas, 56 pendentes
  e `coverageComplete` era `false`. Com cole��o vazia, foram 4 faltas
  conhecidas. A ocorr�ncia permaneceu separada de `/decks`.

O teste com dados reais mede somente o cat�logo ativo naquele momento.
A resolu��o das 56 c�pias pendentes depende da curadoria dos dados. O
backend n�o alterou arquivos em `data/` ou `web/`. QA de navegador e a
su�te completa ficam fora destas verifica��es.

## Extens�o D012 - capa e imagens de refer�ncia

As rotas de exemplos passaram a devolver `coverCard` no �ndice, no detalhe
e no `example` da compara��o, al�m de `imageUrl` por linha no detalhe e na
compara��o. A capa usa o `coverCardSourceUrl` curado, quando ele identifica
exatamente uma linha da mesma lista e essa linha tem uma URL HTTPS v�lida.
Aus�ncia ou erro em campo opcional produz `null`. A API valida a URL sem
consultar o provedor. A curadoria da rela��o entre imagem e refer�ncia fica
com pesquisa de decks. [Contrato HTTP](API.md#exemplos-de-torneio-d012)

Passaram 22 testes de API e 12 de dom�nio com
`python -m unittest discover -s tests -p test_api.py -v` e
`python -m unittest discover -s tests -p test_domain.py -v`. Tr�s testes de
API novos cobrem as tr�s respostas p�blicas/autenticadas, refer�ncia
amb�gua ou de outro exemplo, URLs inv�lidas, preserva��o da linha e
independ�ncia entre imagem e cobertura D012.

Em uma verifica��o separada com banco em mem�ria, o arquivo real dispon�vel
continha apenas o exemplo 31359, com 25 linhas, sem URLs de imagem ou capa
preenchida. A API devolveu `null` para esses campos e manteve as 4 c�pias
mapeadas e 56 pendentes. O caso positivo de imagens foi verificado com
fixtures sint�ticas. As mudan�as ficaram restritas � �rea do backend.

