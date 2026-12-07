# Contrato inicial v1 - 2026-11-29

IDs internos opacos e est�veis, com prefixo de origem. Nunca usar nome isolado como identidade jog�vel. IDs de amostra verificada podem ser `sample:<set>:<number>:<language>:<finish>` para impress�o e `play:<canonical-key>` para identidade. Pesquisador de cartas pode propor padr�o melhor, mantendo os campos abaixo.

## Arquivos de ingest�o
`data/cards.json`: objeto {"schemaVersion":1,"coverage":string,"sources":[...],"playableCards":[],"cardPrints":[]}.
Identidade: {id,name,category:"pokemon"|"trainer"|"energy",copyLimit:4|null,copyLimitKey:string,rulesText:string,equivalenceNote:string|null,isBasic?:boolean,specialRules?:[]}. `isBasic` comprova est�gio B�sico de Pok�mon; aus�ncia n�o autoriza concluir que o deck tem um B�sico. Exce��es como ACE SPEC devem ser configuradas com evid�ncia quando presentes na amostra.
Impress�o: {id,playableId,name,setCode,setName,number,language,finish,regulationMark,imageUrl:null|string,sourceUrl,verifiedAt,legality:{status:"legal"|"illegal"|"unknown",formatId:"standard-br",asOf,sourceUrl,reason}}.
Equival�ncia precisa de evid�ncia; desconhecida n�o � legal. Legalidade marca H/I/J � apenas regra candidata: verificar fonte/data, banimentos e exce��es; cobertura amostral expl�cita.
`data/formats.json`: objeto {schemaVersion:1,formats:[{id,name,region,asOf,regulationMarks,sourceUrl,notes}]}.
`data/decks.json`: objeto {schemaVersion:1,coverage:string,decks:[{id,name,archetype,formatId:"standard-br",origin:"tournament"|"demo",visibility:"public",author,sourceUrl:null|string,tournament:null|{name,date,placement,url},items:[{playableId,quantity,preferredPrintId:null|string}],notes}]}.
N�o fabricar torneios/listas. Se imposs�vel obter lista verific�vel totalmente mapeada, entregar decks vazios e raz�o; uma lista de demonstra��o com cartas reais pode ser adicionada pelo gerente, rotulada como tal, sem atribui��o competitiva.

## API HTTP /api/v1
JSON camelCase; respostas de erro {error:{code,message,details?}}; status coerentes.
- GET /health  {status:"ok",...}; GET /catalog?q=&set=  {cards:[impress�es com playableCard embutido],coverage,sources}; GET /formats.
- POST /auth/register e /auth/login {username,password}  {user:{id,username}} + cookie de sess�o HttpOnly SameSite=Strict; POST /auth/logout; GET /auth/me  {user} (401 sem sess�o).
- GET /collection  {items:[{id,printId,quantity,condition}],...}; PUT /collection {printId,quantity,condition?}  item salvo; quantidade inteira >=0.
- GET /decks  {decks:[...]}, inclui p�blicos e privados do dono; GET /decks/:id  {deck}; POST /decks e PUT /decks/:id {name,visibility,formatId,archetype?,items:[{playableId,quantity,preferredPrintId?}]}  {deck,validation}; DELETE /decks/:id. Origin/owner definidos pelo servidor; n�o edit�veis pelo cliente.
- POST /decks/import {text,name?,visibility?}  {items,validation,errors}; analisar linhas `4 Nome SET 123`, ou `4 <printId>`; linhas n�o resolvidas retornam erro espec�fico; n�o salvar silenciosamente.
- POST /decks/validate {items,formatId?}  {validation:{valid:boolean,errors:[{code,message,...}],warnings:[]},...}; salvar rascunhos inv�lidos permitido, publicar exige valida��o sem pend�ncias.
- PUT /decks/:id/reservation {preserved:boolean,items?:[{collectionItemId,quantity}]}  {reservation,...}. Reservas concretas por lote da cole��o, transacionais, sem sobrealocar. Se items omitido, alocar deterministicamente as c�pias do deck dispon�veis, ou rejeitar com erro claro se insuficientes.
- POST /compare {targetDeckId?,items?,currentDeckId?,mode:"preserve"|"dismantle"}  {rows:[{playableId,name,required,owned,reserved,available,missing,unitPriceCents:null|integer,subtotalCents:null|integer,priceSource:null|{provider,quotedAt,sourceUrl,printId},equivalenceNotes:[]}],summary:{missingCopies,knownCostCents,unpricedCopies,unpricedItems,complete:boolean},mode}. Se desmontar, liberar SOMENTE reservas de currentDeckId no c�lculo; outras permanecem. Se preservar e atual n�o reservado, deduzir sua aloca��o dispon�vel no c�lculo sem gravar. N�o alterar reservas ao simular. Cota��o ausente n�o equivale a zero.
- POST /prices {printId,amountCents,currency:"BRL",provider,quotedAt,sourceUrl?,condition?}  {quote}; manual do usu�rio autenticado, vis�vel s� ao dono. Sem valores de exemplo no seed.

Backend publica detalhamento em docs/API.md e conversa com frontend antes de mudar payloads. Frontend mant�m adaptador de API concentrado. Gerente resolve ambiguidades e executa aceite.
## Extens�o proposta v1.1 - refer�ncias de decks de torneio com mapeamento pendente

A lista competitiva em revis�o n�o deve entrar como deck p�blico validado em data/decks.json. O pesquisador-decks prepara, em arquivo separado data/deck_examples.json, objetos {id,name,archetype,sourceUrl,sourceName,tournament:{name,date,placement,url},formatLabel,listedCopies,items,coverageStatus,coverCardSourceUrl?}. Cada item conserva {sourceName,quantity,setCode,number,sourceCardUrl,playableId:null|string,preferredPrintId:null|string,mappingStatus:"matched"|"pending",legalityStatus:"unknown"|"legal"|"illegal",imageUrl:null|string}. As linhas originais s�o preservadas, inclusive pend�ncias; total por cabe�alho n�o substitui a soma das linhas. Uma primeira expans�o pode trazer at� 12 listas individuais verific�veis de arqu�tipos variados; cada ocorr�ncia precisa de URL pr�pria de decklist, evento, data e coloca��o comprovados. N�o preencher lacunas por overview/core cards.

Imagem � um campo de apresenta��o, separado de identidade jog�vel, variante e legalidade. `imageUrl` s� pode ser preenchida ap�s conferir a imagem na p�gina da pr�pria refer�ncia `sourceCardUrl` ou na linha da decklist cuja �ncora aponta para essa mesma refer�ncia. Usar o PNG principal quando sua URL exata tiver sido validada; n�o inferir arte pelo nome, reconstruir URL por padr�o, nem trocar por outra impress�o. `coverCardSourceUrl` deve apontar para exatamente um item da lista, e a API exp�e `coverCard:null` quando a refer�ncia n�o corresponde a item com imagem. Clientes usam lazy loading e fallback se a imagem for nula ou falhar; imagem n�o confirma impress�o possu�da nem legalidade.

Backend prop�e endpoints p�blicos somente leitura GET /deck-examples e GET /deck-examples/:id, separados de /decks; lista consult�vel n�o concede publica��o/aprova��o de legalidade. POST /deck-examples/:id/compare exige sess�o e retorna linhas resolvidas comparadas com cole��o/reservas, summary:{listedCopies,matchedCopies,unmappedCopies,knownMissingCopies,coverageComplete}, modo e proveni�ncia. knownMissingCopies conta apenas as c�pias de identidades mapeadas, descontadas as reservas conforme modo; unmappedCopies n�o � tratado como falta conhecida nem como zero. coverageComplete s� � true se todas as linhas t�m identity match revisto. Para esta etapa, n�o computar nem exibir pre�o.

Frontend mostra nome/origem/data/coloca��o/fonte, tamanho total, progresso de mapeamento, faltas conhecidas e c�pias pendentes. Uma cobertura parcial deve dizer "faltam X das cartas mapeadas; Y c�pias aguardam correspond�ncia", nunca "faltam X para completar o deck" sem cobertura integral. Legalidade pendente sempre vis�vel. A altera��o � aditiva, sem alterar sem�ntica/rotas da API v1 existente. data/decks.json permanece reservado a decks aceitos pelo fluxo atual.

Expans�o visual: manter as novas listas separadas de `data/decks.json`, adicionar somente decklists completas verific�veis no Limitless e preservar itens pendentes. N�o usar valores USD/BRL vis�veis nas p�ginas; pre�o foi adiado pelo usu�rio.

