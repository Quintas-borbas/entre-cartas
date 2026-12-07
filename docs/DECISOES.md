# Decis�es compartilhadas

## D001 - MVP local, sem servi�os pagos
Python 3.12 + SQLite + UI sem build. Sem hospedagem nesta etapa: PROJETO exige defini��o de hospedagem antes de dados reais. Autentica��o e privacidade ser�o exercitadas localmente. Sem chaves nem aquisi��o de integra��es.

## D002 - IDs e evid�ncia
Separa��o entre impress�o f�sica e identidade jog�vel; equival�ncias audit�veis. Nome sozinho n�o autoriza equival�ncia. Cat�logo amostral verificado, cobertura e pend�ncias expl�citas. Nenhum pre�o BRL sem provedor/data; entrada manual � identificada como manual.

## D003 - Reservas e compara��o
Reservas concretas por lote da cole��o. Desmontar libera somente o deck atual na simula��o, mantendo os demais. Reservas nunca aumentam cole��o; sobrealoca��o � erro. Comparar n�o muda a cole��o nem as reservas.

## D004 - Coordena��o
Quatro agentes no Herdr App/core, com arquivos exclusivos definidos em AGENTS.md. Propostas em docs/trocas/, contratos revisados pelo gerente. N�o editar c�digo de colega enquanto ele estiver trabalhando.

## D005 - Fontes e vig�ncia f�sica
Aceita TCGdex p�blica como fonte candidata para amostra, com atribui��o e verifica��o por registro. Sem inferir cobertura em portugu�s. A carta oficial � comunidade de mar�o/2026 descreve TCG Live; n�o prova a data f�sica da rota��o. A p�gina Play! Pok�mon confirma o princ�pio da regulamenta��o e exce��es de reimpress�o, n�o a legalidade completa de qualquer impress�o. Pend�ncias ficam expl�citas.

## D006 - Valida��o de constru��o
Al�m de 60 cartas e limite por `copyLimitKey`, exigir pelo menos um Pok�mon B�sico. Cat�logo deve informar `isBasic` nas identidades Pok�mon; exce��es de constru��o dependem de regra configurada e evid�ncia. Fonte prim�ria consultada: https://asia.pokemon-card.com/sg/rules/search/?pageNo=10 (regra menciona B�sico, quatro c�pias em 60 cartas, exce��o de Energia B�sica e regras especiais da carta).

## D007 - Manual f�sico localizado e revis�o dos dados
Manual oficial f�sico (revis�o de 21/05/2026) confirmado pelo pesquisador e pelo gerente: https://mcdn.pokemon.com/pokemon-prod/raw/upload/v1/live/static-assets/content-assets/cms2/pdf/play-pokemon/rules/play-pokemon-tcg-tournament-handbook-en.pdf . Se��es 4/4.1.1 sustentam constru��o e marcas; a legalidade individual ainda exige banimentos/erratas/lan�amentos. Mantidas 9 impress�es com status unknown, 7 identidades e nenhum pre�o. Nenhuma lista de torneio entrou no seed sem mapeamento completo. Isso bloqueia o lan�amento com dados competitivos, n�o autoriza preench�-lo com listas inventadas.

## D008 - Unifica��o das implementa��es e propriedade final
O primeiro lan�amento de agentes sem --no-daemon deixou tarefas antigas ativas no daemon ap�s terminar os terminais, causando colis�o de domain/service e HTML/JS. Threads antigas receberam ordem expl�cita de parar; as inst�ncias Herdr t12/t13/t14/t15 ficaram respons�veis pelas respectivas �reas. Backend unificou dom�nio/servi�o/esquema; frontend unificou HTML/CSS/JS. Revis�o independente posterior: 68 testes integrados e 4 testes de aceite HTTP com dados reais passaram. Nenhuma integra��o foi considerada pronta durante a colis�o.

## D009 - Crit�rio de prontid�o e limites do aceite
C�digo local entregue com busca, cole��o, rascunhos, editor, API, autentica��o, pre�os manuais e motor de compara��o. Fluxos positivos de reservas/publica��o usam fixtures explicitamente sint�ticas nos testes; o cat�logo real n�o � promovido a legal para facilitar demonstra��o. QA visual relatado pelo respons�vel frontend em Chrome desktop/390�844; a ferramenta do gerente retornou Node runtime not found, portanto a inspe��o visual n�o foi repetida independentemente. Leitor de tela e cat�logo completo n�o foram validados. Hospedagem p�blica e servi�o de pre�os continuam fora desta entrega.

## D010 - Lista competitiva Limitless 31359 como fonte de pesquisa
O pesquisador-decks transcreveu a ocorr�ncia Limitless listId 31359, atribu�da pela fonte a Vin�cius Fernandez, 1� lugar no LAIC S�o Paulo (tournamentId 574), com 25 refer�ncias/60 c�pias. A lista individual � a fonte da composi��o e a p�gina do torneio � a fonte da ocorr�ncia; preservar essa distin��o e n�o confundir a lista com outras apari��es. Refer�ncias: https://limitlesstcg.com/decks/list/31359 e https://limitlesstcg.com/tournaments/574 . A transcri��o n�o prova identidade f�sica, equival�ncia, legalidade no Standard BR nem licen�a de redistribui��o. Portanto s� entra no seed naveg�vel/compar�vel ap�s curadoria de cada refer�ncia e valida��o de formato; dados incompletos ficam pendentes, sem promover a lista como pronta.

## D011 - Liga Pok�mon como refer�ncia de consulta manual de m�dia
O gerente observou diretamente na p�gina de carta da Liga a se��o "Pre�o M�dio de Venda no Marketplace", com linhas separadas por acabamento, e uma se��o diferente de vendas nos �ltimos tr�s meses. Isso confirma a exist�ncia do r�tulo exibido na p�gina consultada, n�o a f�rmula, popula��o, licen�a de redistribui��o ou API documentada. Refer�ncia de navega��o usada para conferir o formato: https://www.ligapokemon.com.br/?view=cards/card&card=Eevee%20(135/167) . N�o copiar valores observados para dados ou exemplos. O MVP pode registrar a m�dia somente por a��o manual do usu�rio, usando provider "Liga Pok�mon - m�dia de venda no marketplace (informada manualmente)", URL da carta exata, impress�o/acabamento, condi��o expl�cita ou n�o especificada e instante real da consulta. Nunca substituir a m�dia por oferta individual ou pelo resumo de vendas; aus�ncia de dado compat�vel continua sem cota��o. N�o fazer scraping, chamadas a endpoints internos nem ingest�o autom�tica sem fonte de API e autoriza��o verificadas.
## D012 - Exemplos de decks competitivos com cobertura parcial expl�cita

Uma lista publicada por Limitless pode ser exibida como exemplo/refer�ncia de torneio desde que preserve URL da lista, evento, coloca��o, data dispon�vel e as linhas originais. Ela n�o se torna automaticamente deck v�lido no Standard Brasil. Correspond�ncia por identidade jog�vel e legalidade s�o estados separados. Itens cuja identidade ainda n�o foi comprovada permanecem n�o mapeados; n�o s�o descartados nem convertidos em cartas sint�ticas.

Compara��o inicial pode informar faltas entre as c�pias mapeadas, possu�das e dispon�veis, mais c�pias ainda sem correspond�ncia. S� apresentar total de faltas do deck como completo quando todas as linhas estiverem mapeadas; caso contr�rio, declarar cobertura parcial. Pre�os ficam fora desta etapa. Primeira lista de pesquisa: Limitless listId 31359, N's Zoroark, atribu�da a Vin�cius Fernandez, 1� lugar no LAIC 2026-27 em S�o Paulo; lista e evento: https://limitlesstcg.com/decks/list/31359 e https://limitlesstcg.com/tournaments/574 . Esta decis�o n�o aprova os v�nculos nem a legalidade atualmente pendentes.

## D013 - Galeria de cartas e capa com imagem rastre�vel

Expandir os exemplos de torneio em `data/deck_examples.json` com listas individuais completas verificadas no Limitless. A primeira expans�o tem alvo de at� 12 listas de arqu�tipos variados, escolhidas entre resultados recentes do formato TEF-DLR; cada entrada preserva a URL individual da lista, evento, data, coloca��o e todas as linhas/quantidades da fonte. A vis�o de metagame/core cards serve para descobrir arqu�tipos, nunca para reconstruir decklists.

O detalhe do deck exibe cada linha em galeria com imagem e quantidade, e o cart�o de listagem usa a imagem da carta principal. `items[].imageUrl` s� recebe imagem observada na p�gina exata da carta ou na linha exata da decklist cujo link � `sourceCardUrl`. Usar o PNG principal quando a URL exata estiver validada; n�o reconstruir URL nem trocar por outra impress�o. `coverCardSourceUrl` referencia um item da pr�pria lista. Imagem ausente/quebrada usa placeholder. Arte, identidade jog�vel, impress�o preferida e legalidade s�o propriedades independentes; legalidade sem confirma��o continua `unknown`. A UI mant�m a cobertura parcial e a separa��o entre faltas conhecidas e c�pias n�o mapeadas definida em D012. Sem pre�os nesta etapa.

### D013 - confirma��o final da galeria (2026-11-30)

O pesquisador-decks confirmou por HTTP que os seis PNGs principais antes pendentes respondem `200`, `image/png` e assinatura PNG, nas refer�ncias exatas SSP/179, MEG/8, DRI/127, DRI/153, DRI/171 e PRE/127. Com as 155 imagens j� auditadas, a cobertura � 161/161 refer�ncias distintas; o arquivo integrado cont�m 295/295 linhas com PNG principal, sem URLs `_XS` e sem imagem nula. As 12 capas continuam apontando para cartas das pr�prias listas. Esta confirma��o de imagem n�o altera os 26 v�nculos mapeados/694 pendentes, as legalidades `unknown`, nem a aus�ncia de pre�o.

Fontes de descoberta e refer�ncia: https://limitlesstcg.com/decks/lists?format=TEF-DLR ; https://limitlesstcg.com/decks?format=TEF-DLR ; https://limitlesstcg.com/tournaments/574 ; https://limitlesstcg.com/decks/list/31359 . As listas e imagens s� podem ser exibidas com proveni�ncia direta; esta decis�o n�o declara cobertura total, legalidade brasileira ou licen�a adicional para republica��o.

## D014 - Expans�o curada do cat�logo e compara��o das 12 refer�ncias

A primeira expans�o ativa aprovada adiciona ao cat�logo apenas as 14 identidades/26 impress�es cuja refer�ncia exata foi conferida na lista Limitless 31359 e nos registros TCGdex. O total passa de 9 impress�es/7 identidades para 35/21. Acabamento preferido permanece nulo porque a composi��o Limitless n�o prova qual variante f�sica foi usada; legalidade segue `unknown` em todas as impress�es; nenhuma cota��o � importada. Os PNGs das 26 impress�es adicionadas v�m das imagens principais vinculadas �s linhas exatas das refer�ncias Limitless, ap�s auditoria, e s�o compartilhados entre acabamentos apenas para identificar a carta, n�o a variante.

Com os novos IDs ativos, as 12 listas LAIC foram cruzadas novamente por set, n�mero e nome contra o cat�logo ativo: **72/295 linhas e 169/720 c�pias correspondem**; 223 linhas/551 c�pias permanecem pendentes. Em 31359 s�o 15/25 linhas, 31/60 c�pias mapeadas e 29 pendentes. O restante n�o � descartado nem tratado como falta conhecida. Cobertura permanece parcial em todas as listas e `data/decks.json` n�o recebe nenhuma lista publicada.

Refer�ncias: https://limitlesstcg.com/decks/list/31359 ; https://limitlesstcg.com/tournaments/574 ; API TCGdex para IDs exatos, registrada com snapshots e hashes em `docs/pesquisa-cartas.md`. Esta curadoria n�o certifica o Standard Brasil.

## D015 - Cat�logo ativo ampliado em recorte de 12 expans�es

Ativar a importa��o TCGdex revisada para as 12 expans�es selecionadas: cat�logo passa a 2.777 impress�es e 1.710 identidades, preservando os 35 registros curados anteriores. Isto representa 12 de 221 sets no �ndice do provedor, n�o cobertura integral do Pok�mon TCG nem certifica��o de formato. As 2.777 legalidades ficam `unknown`; pre�os estrangeiros s�o descartados; acabamentos e identidade jog�vel mant�m os limites do importador.

Das 2.777 impress�es, 2.746 t�m imagem e 31 n�o. URL de imagem s� � constru�da a partir do campo `image` expl�cito do registro TCGdex, anexando `/low.webp` conforme a documenta��o oficial; campos ausentes ou inv�lidos continuam nulos e a interface exibe placeholder. O cat�logo � consultado sob demanda na busca, com no m�ximo 60 cartas renderizadas inicialmente e pagina��o "Mostrar mais", para n�o recriar a renderiza��o simult�nea de milhares de cards. A cobertura permanece parcial: 449 pend�ncias reportadas (26 detalhes de carta ausentes do cache, 423 revis�es de variantes/dimens�es, regras especiais ou limite por nome). Pend�ncia n�o significa carta falsa nem legalidade inv�lida; n�o � promovida sem curadoria.

Fontes: snapshots TCGdex e hashes no relat�rio `docs/pesquisa-cartas.md`; [FAQ TCGdex](https://tcgdex.dev/faq) e [Assets TCGdex](https://tcgdex.dev/assets) explicam campo de imagem opcional e sufixos de qualidade/extens�o. Nenhuma imagem bin�ria � armazenada no reposit�rio. Sem servi�os pagos.

## D016 - Remapeamento das 12 listas ap�s ampliar o cat�logo

Ap�s D015, o pesquisador-decks refez a correspond�ncia das listas usando apenas impress�es/identidades do cat�logo ativo, exigindo correspond�ncia �nica de refer�ncia Limitless, set, n�mero e nome. O resultado � **165/295 linhas e 387/720 c�pias mapeadas**; 130 linhas/333 c�pias continuam pendentes. Por lista, cada status permanece parcial. Em 31359: 15/25 linhas, 31/60 c�pias mapeadas, 29 pendentes. As 295 linhas originais foram preservadas; prefer�ncia f�sica continua nula e legalidade `unknown`. Compara��o mostra faltas somente sobre c�pias mapeadas e separa as n�o mapeadas. Sem pre�os, deck publicado ou promo��o de legalidade.

Verifica��o: `python -m unittest discover -s tests -v` - 116 testes passaram ap�s alinhar os testes � cobertura ativa. HTTP local confirmou cat�logo 2.777/2.746 imagens, 12 capas e 387 c�pias mapeadas. Relat�rios detalhados: `docs/pesquisa-decks.md`, `docs/trocas/decks.md`.

