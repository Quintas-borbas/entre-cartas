# API local v1

Base `/api/v1`, JSON camelCase UTF-8. O servidor tamb�m entrega `web/` em `/`.
Inicializa��o: `python -m app.server --port 8000` (127.0.0.1). Banco em
`var/tcg.sqlite3`, substitu�vel por `TCG_DB_PATH`. Sem depend�ncias externas.
Diret�rio de ingest�o configur�vel por `--data-dir` ou `TCG_DATA_DIR`; banco
tamb�m aceita `--db-path`. Para aceite sem editar seed:
`create_server(port=0, db_path=..., data_dir=..., web_dir=...)` de `app.server`.
Consultar `server.server_port`; iniciar `serve_forever` em thread; ao terminar,
usar `shutdown()`, `server_close()` e `server.service.close()`.

## Sess�o e erros

Registro e login recebem `{username,password}` e retornam `{user:{id,username}}`.
Senha: 8-1024 caracteres; username: 3-40 caracteres.
Cookie `tcg_session` HttpOnly, SameSite=Strict, Path=/, validade de 7 dias.
Usar `credentials:'same-origin'`. N�o enviar userId: identidade vem da sess�o.
Muta��es com Origin diferente do servidor s�o rejeitadas.
Erros: `{error:{code,message,details?}}`; 400 payload, 401 autentica��o,
404 recurso ausente ou privado, 409 conflito/reserva, 422 publica��o inv�lida.

## Rotas

Todas relativas � base. Leitura do cat�logo, formatos, decks p�blicos e exemplos de torneio � an�nima.
Demais opera��es exigem sess�o, incluindo validar e analisar importa��o.

| M�todo | Caminho | Corpo / resposta |
|---|---|---|
| GET | `/health` | `{status:'ok',catalogPrints,seedDecks,pendingImports}` |
| GET | `/catalog?q=&set=` | `{cards:[{...print,playableCard}],coverage,sources}` |
| GET | `/formats` | `{formats:[...]}` |
| POST | `/auth/register`, `/auth/login` | `{username,password}`  `{user}` + cookie |
| POST | `/auth/logout` | `{}`  `{ok:true}` e revoga sess�o |
| GET | `/auth/me` | `{user}` ou 401 |
| GET | `/collection` | `{items:[{id,printId,quantity,condition,reserved}],reservations:[...]}`; enriquecer pelo cat�logo |
| PUT | `/collection` | `{printId,quantity,condition?}`  `{item}`; 0 remove lote sem reservas |
| GET | `/decks?archetype=&tournament=` | `{decks:[...],coverage}`; p�blicos + privados do dono |
| GET | `/decks/:id` | `{deck}`; inclui `items`, `validation`, `ownerId`; seed tem ownerId null |
| GET | `/deck-examples` | `{examples:[...]}`; metadados e cobertura de refer�ncias de torneio |
| GET | `/deck-examples/:id` | `{example}`; inclui linhas originais do exemplo |
| POST | `/deck-examples/:id/compare` | `{mode,currentDeckId?}`  `{example,rows,summary,mode}`; exige sess�o |
| POST | `/decks` | `{name,visibility,formatId,archetype?,items}`  `{deck,validation}` |
| PUT | `/decks/:id` | mesmo corpo; somente dono; editar deck reservado requer liberar reserva |
| DELETE | `/decks/:id` | `{ok:true}`; somente dono, libera reserva desse deck |
| POST | `/decks/validate` | `{items,formatId?}`  `{validation}` |
| POST | `/decks/import` | `{text,formatId?,name?,visibility?}`  `{items,validation,errors}`; n�o salva |
| PUT | `/decks/:id/reservation` | `{preserved,items?:[{collectionItemId,quantity}]}`  `{reservation}` |
| POST | `/compare` | `{targetDeckId?,items?,currentDeckId?,mode}`  compara��o abaixo |
| POST | `/prices` | `{printId,amountCents,currency:'BRL',provider,quotedAt,sourceUrl?,condition?}`  `{quote}` |

Items de deck: `{playableId,quantity,preferredPrintId?}`. Quantidades inteiras
positivas; rascunhos podem ter quantidade total diferente de 60 e pend�ncias.
Publicar exige 60 cartas, ao menos um Pok�mon B�sico confirmado (`isBasic:true`), limites de c�pias e legalidade verificada. Falha 422 `DECK_INVALID` inclui `error.details.validation`. Identidades
com mesmo `copyLimitKey` compartilham limite; energia com `copyLimit:null` �
ilimitada conforme dado verificado. N�o deduzimos legalidade da marca.
Regra especial configur�vel por identidade em `specialRules:[{key,limit,sourceUrl}]`:
conta c�pias de todas as identidades com a mesma key. Regra sem estrutura/fonte
gera `SPECIAL_RULE_PENDING`; excesso gera `SPECIAL_RULE_LIMIT`. N�o h� regra
especial presumida ou identifica��o por semelhan�a de nome.

Importa��o aceita `4 <printId>` ou `4 Nome SET 123`; cabe�alhos Pok�mon,
Trainer/Treinador e Energy/Energia, linhas vazias e coment�rios s�o ignorados.
Nome/expans�o/n�mero amb�guos retornam erro por linha; nunca escolhemos uma
identidade por semelhan�a de nome. Erros da valida��o t�m `{code,message,...}`.

Reserva � `{deckId,preserved,items:[{collectionItemId,quantity}]}`. Aloca��o
autom�tica exige todas as c�pias dispon�veis; insufici�ncia retorna 409 com
detalhes. Lotes concretos, outras reservas e condi��o s�o preservados.

## Compara��o

`mode` obrigat�rio: `preserve` ou `dismantle`. Informar exatamente um entre
`targetDeckId` e `items`. `currentDeckId` � opcional e exige propriedade do deck.
Desmontar libera somente sua reserva na simula��o; preservar aloca o atual
virtualmente se ainda n�o reservado, rejeitando insufici�ncia. Nunca grava.

Resposta `{rows,summary,mode,validation}`. Cada linha tem `playableId,name,
required,owned,reserved,available,missing,unitPriceCents,subtotalCents,
priceSource,equivalenceNotes,excludedOwned`. owned/reserved/available contam c�pias eleg�veis; excludedOwned informa c�pias sem legalidade confirmada. Pre�o/subtotal ausente � `null`, nunca zero; subtotal 0 s� quando nada falta.
`priceSource` � `{provider,quotedAt,sourceUrl,printId,currency:'BRL',manual:true}`.
Somente impress�es legais para o formato contam como dispon�veis/pre�os.
Identidade com legalidade pendente aparece na valida��o e n�o � considerada legal.
Escolha de pre�o: �ltima cota��o manual por impress�o/condi��o do usu�rio,
depois a menor entre impress�es legais equivalentes; em empate, ID est�vel.

`summary`: `{missingCopies,knownCostCents,unpricedCopies,unpricedItems,complete,
currency:'BRL'}`. `complete` significa todas as faltantes cotadas; validade da
lista fica em `validation.valid`. Cota��es manuais s�o privadas e n�o s�o
valores de mercado verificados. Compara��o de lista inv�lida � permitida com
valida��o expl�cita. Ordena��o por custo/faltantes pode usar estes totais no cliente.

## Exemplos de torneio (D012)

Os exemplos s�o refer�ncias somente para leitura, carregadas de
`deck_examples.json` no diret�rio de ingest�o. Esse arquivo usa
`{schemaVersion:1,examples:[...]}` e fica separado do seed de `/decks`.
A lista e o detalhe trazem `id`, `name`, `archetype`, `sourceName`,
`sourceUrl`, `player` (se dispon�vel), `tournament:{name,date,placement,url}`
e `formatLabel`. `tournament.date` pode ser `null`. O campo `sourceUrl`
aponta para a composi��o, `tournament.url` para o evento. O r�tulo do formato
� o da fonte do torneio.

O detalhe acrescenta `items` na ordem da fonte, com `sourceName`, `quantity`,
`setCode`, `number` (texto), `sourceCardUrl`, `playableId`, `preferredPrintId`,
`mappingStatus` (`matched` ou `pending`) e `legalityStatus` (`unknown`, `legal`
ou `illegal`). Uma linha conta como mapeada quando o arquivo declara `matched`
e a identidade existe no cat�logo carregado. Uma linha sem v�nculo dispon�vel
� devolvida como `pending`, com IDs nulos e proced�ncia preservada. Uma
impress�o preferida ausente no cat�logo ou incompat�vel com a identidade �
retornada como `null`, sem perder o v�nculo de identidade.

O �ndice, o detalhe e o `example` da compara��o tamb�m incluem
`coverCard: null | {sourceName,setCode,number,sourceCardUrl,imageUrl}`.
A capa � resolvida quando o `coverCardSourceUrl` opcional do arquivo
corresponde exatamente ao `sourceCardUrl` de uma �nica linha do mesmo exemplo
e essa linha tem imagem v�lida. Sem correspond�ncia �nica ou sem imagem,
`coverCard` � `null`.

No detalhe e no `example` da compara��o, cada linha inclui
`imageUrl: null | string`. A URL vem da curadoria da refer�ncia de origem.
A API aceita URLs HTTPS absolutas com host, sem credenciais e sem espa�os
ou caracteres de controle. Imagem ausente ou inv�lida vira `null` e a linha
continua dispon�vel para a galeria. A API valida a URL localmente. A imagem
pode aparecer em uma linha pendente e n�o comprova legalidade nem acabamento.

A lista e o detalhe calculam os campos de cobertura pelas linhas:

- `listedCopies` � a soma de todas as quantidades da fonte.
- `matchedCopies` � a soma das quantidades efetivamente mapeadas.
- `unmappedCopies` � a quantidade que aguarda correspond�ncia.
- `coverageComplete` indica que todas as linhas t�m correspond�ncia.
  `coverageStatus` espelha esse estado como `complete` ou `partial`.

O POST retorna o mesmo `example` do detalhe. Cada linha de `rows` agrega uma
identidade mapeada e tem `{playableId,name,required,owned,reserved,available,missing}`.
`owned` conta c�pias f�sicas da identidade na cole��o da sess�o. `available`
desconta as reservas por lote. A legalidade segue no dado de origem, em
`example.items[].legalityStatus`, independente da disponibilidade f�sica.
A resposta trata quantidades e cobertura de identidade, sem valida��o de
constru��o nem pre�os.

`summary` agrega `{listedCopies,matchedCopies,unmappedCopies,knownMissingCopies,coverageComplete}`.
`knownMissingCopies` soma somente o `missing` das identidades mapeadas.
Com cobertura parcial, mostre as faltas conhecidas e as c�pias pendentes
separadamente. Com nenhuma identidade mapeada, `rows` fica vazio e
`knownMissingCopies` � 0, com `unmappedCopies` igual a `listedCopies`.

`mode` � obrigat�rio e aceita `preserve` ou `dismantle`. `currentDeckId` � opcional e, se informado, deve
pertencer ao usu�rio da sess�o. Preservar considera as reservas existentes e
simula a aloca��o integral do deck atual se ele ainda n�o estiver reservado,
pelas regras do seu formato. Desmontar libera somente a reserva do deck
atual no c�lculo. A opera��o n�o grava a simula��o.

Erros da compara��o incluem `AUTH_REQUIRED` (401), `INVALID_MODE` e
`INVALID_DECK_ID` (400), `DECK_NOT_FOUND` para o atual ausente ou alheio (404)
e `INSUFFICIENT_COLLECTION` (409) com `error.details.missing` por identidade
na aloca��o virtual. Um exemplo ausente retorna `DECK_EXAMPLE_NOT_FOUND`
(404). A lista retorna `{examples:[]}` em diret�rio sem o arquivo. Se houver
arquivo inv�lido ou sem acesso, as rotas de leitura/compara��o retornam
`DECK_EXAMPLES_UNAVAILABLE` (503). Elas leem a vers�o atual do arquivo a cada
consulta.

## Ingest�o do cat�logo e dos decks publicados

Arquivos `data/` s�o recarregados quando mudam, a cada requisi��o: importar amostra offline n�o
exige reiniciar. Banco novo sem arquivos inicia vazio, com cobertura expl�cita;
em banco existente os registros persistidos s�o preservados para manter v�nculos.
JSON inv�lido mant�m o cat�logo anterior e informa diagn�stico `pendingImports`.
Nunca h� dados sint�ticos em seed. Pre�o n�o tem seed. Condi��o padr�o de
lote/cota��o � `unspecified`; reduzir quantidade abaixo de reserva d� 409
`COLLECTION_RESERVED`. O servidor entrega `/` com query ou fragmento; o frontend
adota `/#deck/<id>` como URL p�blica. Acesso ao conte�do sempre passa por
`GET /decks/:id`, que passa a responder 404 quando o dono revoga a publica��o.
Escritas POST/PUT exigem Content-Type application/json. Datas futuras de cota��o
s�o rejeitadas; data sem hora assume UTC.

