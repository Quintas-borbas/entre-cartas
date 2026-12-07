# Entre Cartas - comparador de decks Pok�mon TCG

MVP local para quem joga o TCG f�sico: cadastro da cole��o, montagem de decks e compara��o das cartas dispon�veis com uma lista desejada. O sistema calcula o que falta em dois cen�rios - preservar ou desmontar o deck atual - sem contar a mesma carta duas vezes. Pre�os s�o manuais e identificados por fonte e data; aus�ncia de pre�o continua expl�cita.

## O que foi implementado

- API HTTP em Python 3.12 usando a biblioteca padr�o, com sess�es, senhas derivadas com salt e banco SQLite.
- Interface responsiva em HTML, CSS e JavaScript, com busca, cole��o, editor de decks e compara��o.
- Motor de equival�ncia entre impress�es e identidades jog�veis, reservas transacionais e checagem de privacidade no servidor.
- Importadores e testes automatizados para regras, API, dados e fluxos principais.

O c�digo nasceu de um trabalho coordenado em agentes Herdr, com pap�is para pesquisa de cartas, pesquisa de decks, backend e frontend. As decis�es t�cnicas e o contrato da API est�o em [`docs/`](docs/). O Herdr foi usado durante o desenvolvimento; n�o � uma depend�ncia para executar o aplicativo.

## Executar localmente

Requer Python 3.12 ou superior. N�o h� depend�ncias obrigat�rias nem servi�o pago.

```powershell
python -m app.server --port 8000 --db-path :memory:
```

Abra `http://127.0.0.1:8000`. Para manter sua cole��o entre sess�es, omita `--db-path :memory:`. O banco local ficar� em `var/tcg.sqlite3`, ignorado pelo Git. N�o exponha esta vers�o diretamente na internet: o servidor foi feito para `127.0.0.1` e n�o inclui a infraestrutura operacional de um servi�o p�blico.

```powershell
python -m unittest discover -s tests -p test_domain.py -v
python -m unittest discover -s tests -p test_api.py -v
```

## Dados, direitos e limites

O cat�logo parcial em `data/cards.json` deriva de registros TCGdex e inclui a fonte de cada carta. Os metadados da base TCGdex s�o licenciados sob MIT; veja [`THIRD_PARTY.md`](THIRD_PARTY.md). As imagens das cartas **n�o** s�o armazenadas aqui: a interface usa URLs externas, com direitos pertencentes aos respectivos titulares. Este projeto n�o � afiliado � The Pok�mon Company.

As listas de torneio do arquivo local original n�o acompanham esta publica��o porque sua redistribui��o n�o foi confirmada. `data/deck_examples.json` � uma lista vazia v�lida para a interface; h� c�digo e contrato de importa��o para adicionar exemplos ap�s uma revis�o de direitos e proveni�ncia. Alguns testes hist�ricos de integra��o de listas dependem desse conjunto privado de pesquisa e n�o s�o parte da su�te indicada acima.

O cat�logo n�o cobre todas as cartas, idioma ou legalidade atual do formato Padr�o brasileiro. Legalidade desconhecida n�o � tratada como v�lida, e n�o existe integra��o licenciada de pre�os. Uma estimativa parcial nunca deve ser confundida com custo final.

## Pr�ximos passos

Revisar legalidade com fontes atuais, ampliar a cobertura de identidades e variantes, definir uma fonte autorizada para listas e pre�os brasileiros, e preparar uma arquitetura de hospedagem p�blica. Contribui��es e relatos de problemas s�o bem-vindos com fonte verific�vel.

## Licen�a

O c�digo original deste reposit�rio � distribu�do sob a [licen�a MIT](LICENSE). Dados e marcas de terceiros t�m seus pr�prios direitos, descritos em [`THIRD_PARTY.md`](THIRD_PARTY.md).

