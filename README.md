# caderno-de-erros-nosql
Caderno de erros inteligente com MongoDB (trabalho de BD NoSQL, UFU)

# Descrição do Sistema

O Caderno de Erros é uma aplicação voltada para estudantes que desejam
organizar, acompanhar e revisar os erros cometidos durante seus estudos.

A proposta do sistema é transformar erros cometidos em exercícios,
provas, listas de questões e outras atividades acadêmicas, 
permitindo que o estudante registre suas dificuldades
e acompanhe sua evolução ao longo do tempo.

O sistema permitirá o cadastro de erros associados a diferentes disciplinas
e assuntos, incluindo informações como descrição do erro, tipo de
dificuldade, nível de dificuldade, quantidade de vezes que o erro foi
cometido e palavras-chave relacionadas ao conteúdo.

Também será possível registrar revisões dos erros cadastrados,
informando a data da revisão, o resultado obtido e observações sobre
o desempenho do estudante.

A aplicação contará com funcionalidades de consulta e organização
dos erros, possibilitando a filtragem por disciplina, assunto,
tipo e dificuldade. Além disso, poderá auxiliar na identificação
de erros recorrentes e na priorização de conteúdos que precisam
ser revisados.

# Tecnologias Utilizadas

- Python: linguagem utilizada no desenvolvimento da aplicação.
- MongoDB Atlas: banco de dados NoSQL orientado a documentos,
  utilizado para armazenamento das informações.
- PyMongo: biblioteca responsável pela comunicação entre Python
  e MongoDB.
- python-dotenv: biblioteca utilizada para carregar variáveis
  de ambiente, como a string de conexão ao banco.
- Redis Stack: cache de login e estruturas probabilísticas.

# Redis: login e estatísticas de uso

Esta etapa adiciona Redis ao sistema sem substituir o MongoDB, que continua
como fonte persistente dos usuários e erros.

| Estrutura | Chave | Uso no projeto |
| --- | --- | --- |
| Cache com TTL | `auth:session:<token>` | Sessão do login por 30 minutos. |
| Bloom Filter | `users:emails` | Evita consultar o MongoDB para e-mails que certamente não existem. |
| HyperLogLog | `stats:unique-users:<data>` | Estima usuários únicos que fizeram login no dia. |
| Count-Min Sketch | `stats:login-frequency` e `stats:event-frequency` | Estima logins por usuário e eventos como cadastros e revisões. |

## Executar a etapa Redis

1. Copie `.env.example` para `.env` e preencha `MONGODB_URI`.
2. Crie/atualize os usuários de demonstração (todos usam a senha `senha123`):
   `python database/criar_usuarios.py`.
3. Instale as dependências: `pip install -r requirements.txt`.
4. Inicie o Redis Stack: `docker compose up -d`.
5. Inicie a API: `uvicorn api.main:app --reload`.

Faça `POST /auth/login` com `{"email":"ana@email.com","senha":"senha123"}`.
Use o token retornado como `Authorization: Bearer <token>` em `GET /auth/me`.
Após alguns logins, consulte `GET /stats/usage` para ver as estimativas.

## Interface com login

Com a API e o Redis em execução, inicie a interface com:

```powershell
streamlit run frontend/app.py
```

Ela abrirá uma tela de login. Entre com `ana@email.com` e `senha123`.
O token da sessão fica somente na sessão do navegador e o botão **Sair**
invalida a chave correspondente no Redis.

# Neo4j: grafo de relacionamentos

Foi adicionado um grafo no Neo4j Aura sem substituir o MongoDB, que continua como fonte dos dados. O grafo é montado a partir dos erros cadastrados e representa as conexões entre usuários, erros, assuntos, disciplinas e palavras-chave.

**Por que um grafo?** No MongoDB, uma tag como "MongoDB" é um texto repetido dentro de cada documento. No grafo ela é um único nó, e os erros que a usam apontam para ele. Assim, a ligação entre erros diferentes fica guardada como relacionamento, sem precisar de agregação.

## Modelo

```
(Usuario)-[:COMETEU]->(Erro)-[:SOBRE]->(Assunto)-[:PERTENCE_A]->(Disciplina)
                        |                  |
                        |                  +-[:PRE_REQUISITO_DE]->(Assunto)
                        +-[:TEM_PALAVRA_CHAVE]->(PalavraChave)
```

| Vértice | Origem | Propriedades |
|---|---|---|
| `Usuario` | campo `usuarioEmail` | `email` |
| `Erro` | documento da coleção `erros` | `mongo_id`, `descricao`, `tipo`, `dificuldade`, `quantidadeErros`, `status` |
| `Assunto` | campo `assunto` | `nome`, `disciplina` |
| `Disciplina` | campo `materia` | `nome` |
| `PalavraChave` | itens de `tags` | `nome` |

| Relacionamento | Significado |
|---|---|
| `COMETEU` | usuário cometeu o erro |
| `SOBRE` | erro trata de um assunto |
| `PERTENCE_A` | assunto pertence a uma disciplina |
| `TEM_PALAVRA_CHAVE` | erro marcado com a tag |
| `PRE_REQUISITO_DE` | assunto é base de outro |

O erro é um nó e as revisões não viram nós: continuam embutidas no documento do MongoDB, e o nó guarda o `mongo_id` para voltar a ele. Foram criadas constraints de unicidade em todos os tipos de nó (o `Assunto` é único pelo par nome + disciplina).

## Como executar

1. Crie uma instância gratuita no [Neo4j Aura](https://console.neo4j.io) e preencha no `.env` as variáveis `NEO4J_URI`, `NEO4J_USERNAME` e `NEO4J_PASSWORD` (modelo no `.env.example`).
2. `pip install -r requirements.txt`
3. `python database/criar_banco.py` (os exemplos agora incluem o campo `usuarioEmail`)
4. `python database/criar_grafo.py` (cria as constraints)
5. `python database/carregar_grafo.py` (lê o MongoDB e monta o grafo; pode ser repetido sem duplicar dados)

> Em redes que interceptam o TLS, a conexão pode falhar com `CERTIFICATE_VERIFY_FAILED`. Nesse caso, use `neo4j+ssc://` no `NEO4J_URI`.

## Consultas de exemplo

```cypher
// Grafo completo
MATCH p = (u:Usuario)-[:COMETEU]->(e:Erro)-[:SOBRE]->(a:Assunto)-[:PERTENCE_A]->(d:Disciplina)
RETURN p

// Erros conectados por palavras-chave em comum
MATCH p = (e1:Erro)-[:TEM_PALAVRA_CHAVE]->(k:PalavraChave)<-[:TEM_PALAVRA_CHAVE]-(e2:Erro)
WHERE e1.mongo_id < e2.mongo_id
RETURN p

// Pré-requisitos entre assuntos
MATCH p = (b:Assunto)-[:PRE_REQUISITO_DE]->(d:Assunto)
RETURN p
```

## Prints

Erros conectados por palavras-chave compartilhadas:

![Erros e palavras-chave compartilhadas](print%20Neo4j/grafo_erros_palavras_chave_compartilhadas.png)

Grafo completo (usuário, erro, assunto e disciplina):

![Usuário, erro, assunto e disciplina](print%20Neo4j/grafo_usuario_erro_assunto_disciplina.png)

Pré-requisitos entre assuntos:

![Pré-requisitos](print%20Neo4j/grafo_pre_requisitos.png)

### Neo4j: grafo carregado no Aura
Desenho do grafo gerado a partir dos documentos do MongoDB. Cada ponto é um nó (usuário, erro, disciplina, assunto ou palavra-chave) e cada linha é um relacionamento entre eles.

![Grafo no Neo4j Aura](print%20Neo4j/grafo-aura.png)

### Neo4j: visão geral com legenda
Mesmo grafo na interface do Aura, com a contagem de nós e relacionamentos por tipo: `COMETEU`, `SOBRE`, `PERTENCE_A`, `TEM_PALAVRA_CHAVE` e `PRE_REQUISITO_DE`.

![Visão geral do grafo com legenda](print%20Neo4j/grafo-visao-geral.png)

### Neo4j: sugestões de revisão
Resposta do endpoint `GET /grafo/sugestoes` para a usuária Ana.

![Resposta do endpoint /grafo/sugestoes](print%20Neo4j/sugestoes.png)


## Funcionalidade baseada no grafo: sugestão de assuntos

Rota GET /grafo/sugestoes (exige login). Responde: "quem erra nos mesmos assuntos que eu também erra em quais outros assuntos?". São os assuntos em que o usuário provavelmente vai ter dificuldade.

A consulta percorre o caminho Usuario → Erro → Assunto ← Erro ← outro Usuario → Erro → Assunto novo, ignora os assuntos que o usuário já errou e ordena pela relevância (quanto mais assuntos em comum com o outro usuário, maior o peso).

Por que o grafo: no Neo4j é uma consulta Cypher curta que segue os relacionamentos. No MongoDB seria preciso juntar a coleção erros com ela mesma duas vezes ($lookup dentro de $lookup) e depois filtrar e agrupar; o Redis não percorre relacionamentos.

Para testar, o criar_banco.py inclui erros de exemplo de Ana, Bruno e Carla com assuntos em comum.

## Funcionalidade baseada no grafo: trilha de estudo

Rota `GET /grafo/trilha` (exige login). Responde: "por onde devo começar a estudar cada assunto em que errei?". Para cada assunto em que o usuário errou, a rota devolve a cadeia de pré-requisitos até ele, na ordem de estudo, marcando em cada assunto se o usuário errou (`errou`). O campo `comece_por` indica o primeiro assunto da cadeia em que o usuário errou, o ponto de partida mais lógico.

Exemplo para a Ana, em "Equações do segundo grau": Operações básicas → Produtos notáveis → Fatoração → Equações do segundo grau. Ela errou Produtos notáveis e o próprio assunto, então `comece_por` é Produtos notáveis.

Algoritmo: a rota usa o `shortestPath` (caminho mais curto) do Neo4j para montar a trilha de pré-requisitos até cada assunto errado.

Por que o grafo: os pré-requisitos são relações `PRE_REQUISITO_DE` entre assuntos, formando cadeias de 3 a 4 níveis por disciplina. No MongoDB, o `$graphLookup` percorre cadeias recursivas, mas não há um operador pronto de caminho mais curto, e os pré-requisitos teriam de ficar como listas dentro dos documentos.

Para testar: carregue o grafo com `python database/carregar_grafo.py`, faça login como Ana e execute `GET /grafo/trilha`. O script `python database/trilha_estudo.py` mostra a mesma trilha no terminal.

Resposta da rota para a usuária Ana:

![Resposta da rota /grafo/trilha](print%20Neo4j/trilha_estudo_api.png)

Script da trilha executado no terminal:

![Script trilha_estudo.py](print%20Neo4j/trilha_estudo_terminal.png)

Cadeias de pré-requisitos no Neo4j Aura:

![Trilhas no Neo4j Aura](print%20Neo4j/trilha_grafo_aura.png)

## O que o grafo faz que MongoDB/Redis não fazem facilmente

**Pergunta:** qual funcionalidade pode ser implementada a partir de um grafo que não poderia ser facilmente implementada com MongoDB/Redis?

**Resposta:** a recomendação de assuntos por usuários parecidos (`GET /grafo/sugestoes`). Ela precisa seguir relacionamentos por vários saltos e contar coincidências pelo caminho:

`Usuario → Erro → Assunto ← Erro ← outro Usuario → Erro → Assunto novo`

| Banco | Como seria a funcionalidade |
|---|---|
| **Neo4j** | Uma consulta Cypher curta que descreve esse caminho. O banco segue os relacionamentos, e a relevância é a contagem de assuntos em comum. |
| **MongoDB** | É possível, mas exige juntar a coleção `erros` com ela mesma duas vezes (`$lookup` dentro de `$lookup`), agrupar por usuário, calcular a sobreposição entre usuários, descartar os assuntos que o usuário já errou e ordenar. O resultado é um pipeline longo, difícil de ler e de manter. |
| **Redis** | Não percorre relacionamentos. Seria preciso montar e manter manualmente conjuntos por usuário e por assunto, e calcular as interseções na aplicação. |

**Conclusão:** o MongoDB e o Redis não tornam isso impossível, mas a complexidade cresce a cada salto no caminho. No grafo, os relacionamentos são guardados como relacionamentos, então seguir mais um salto é acrescentar um trecho à consulta.

A trilha de estudo (`GET /grafo/trilha`) é um segundo exemplo: o Cypher traz o `shortestPath` pronto, enquanto o MongoDB tem o `$graphLookup`, que percorre cadeias recursivas mas não tem operador equivalente de caminho mais curto.

# Justificativa da Escolha do MongoDB

O MongoDB foi escolhido por ser um banco de dados NoSQL orientado
a documentos, permitindo armazenar informações em estruturas
semelhantes a JSON.
Essa característica é adequada ao Caderno de Erros, pois cada erro
pode possuir diferentes informações e quantidades de revisões.
A utilização de documentos embutidos permite armazenar o histórico
de revisões diretamente no documento correspondente ao erro,
facilitando a representação de informações relacionadas.
Além disso, a flexibilidade do MongoDB permite que novos campos
e funcionalidades sejam incorporados ao sistema conforme sua evolução,
sem exigir uma estrutura rígida de tabelas.

# Exemplos de Documentos

O script `database/criar_banco.py` realiza a criação do banco,
da coleção e a inserção de documentos de exemplo no MongoDB Atlas.
