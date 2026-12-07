"""
Serviço do Neo4j para a API.

Segue a mesma ideia do RedisService: uma classe que concentra o acesso ao
banco, para o main.py não precisar conhecer detalhes de Cypher.

Papel de cada banco:
- MongoDB: fonte da verdade (o erro com as revisões embutidas).
- Neo4j:   visão dos RELACIONAMENTOS entre erros, assuntos, disciplinas etc.
"""
from neo4j import GraphDatabase

# Pré-requisitos entre assuntos. Não existem no MongoDB: são conhecimento
# sobre os assuntos. É a mesma lista do database/carregar_grafo.py.
# Formato: (disciplina, assunto_base, assunto_que_depende_dele)
PRE_REQUISITOS = [
    ("Banco de Dados NoSQL", "MongoDB", "Documentos embutidos"),
    ("Programação Python", "Estruturas condicionais", "Estruturas de repetição"),
    ("Matemática", "Produtos notáveis", "Equações do segundo grau"),
    ("Estatística", "Média aritmética", "Medidas de tendência central"),
]

# MERGE = "cria se não existir, senão reutiliza". É ele que faz duas tags
# iguais virarem o mesmo nó, e evita duplicar nós ao sincronizar de novo.
CYPHER_ERRO = """
MERGE (u:Usuario {email: $email})
MERGE (d:Disciplina {nome: $materia})
MERGE (a:Assunto {nome: $assunto, disciplina: $materia})
MERGE (a)-[:PERTENCE_A]->(d)
MERGE (e:Erro {mongo_id: $mongo_id})
SET e.descricao = $descricao,
    e.tipo = $tipo,
    e.dificuldade = $dificuldade,
    e.quantidadeErros = $quantidadeErros,
    e.status = $status
MERGE (u)-[:COMETEU]->(e)
MERGE (e)-[:SOBRE]->(a)
"""

CYPHER_TAGS = """
MATCH (e:Erro {mongo_id: $mongo_id})
UNWIND $tags AS tag
MERGE (p:PalavraChave {nome: tag})
MERGE (e)-[:TEM_PALAVRA_CHAVE]->(p)
"""

CYPHER_PRE_REQUISITO = """
MERGE (d:Disciplina {nome: $disciplina})
MERGE (base:Assunto {nome: $base, disciplina: $disciplina})
MERGE (base)-[:PERTENCE_A]->(d)
MERGE (dep:Assunto {nome: $dependente, disciplina: $disciplina})
MERGE (dep)-[:PERTENCE_A]->(d)
MERGE (base)-[:PRE_REQUISITO_DE]->(dep)
"""


class Neo4jService:
    def __init__(self, uri: str, username: str, password: str):
        # O driver só abre a conexão de fato na primeira consulta. Por isso,
        # se o Neo4j estiver fora do ar, o resto da API continua funcionando.
        self.driver = GraphDatabase.driver(uri, auth=(username, password))

    def close(self):
        self.driver.close()

    # ---------------------------------------------------------
    # SINCRONIZAR: recria o grafo a partir dos documentos do MongoDB
    # ---------------------------------------------------------
    def sincronizar(self, documentos: list) -> dict:
        with self.driver.session() as sessao:
            # execute_write roda tudo em UMA transação: ou o grafo é todo
            # recriado, ou nada muda. Sem isso, uma falha no meio deixaria o
            # grafo apagado pela metade.
            return sessao.execute_write(self._recriar_grafo, documentos)

    @staticmethod
    def _recriar_grafo(tx, documentos):
        # Começa do zero (as constraints continuam existindo)
        tx.run("MATCH (n) DETACH DELETE n")

        carregados = 0
        ignorados = 0

        for doc in documentos:
            # Sem usuário não há como ligar o erro a alguém
            if not doc.get("usuarioEmail"):
                ignorados += 1
                continue

            mongo_id = str(doc["_id"])  # ObjectId -> texto

            tx.run(
                CYPHER_ERRO,
                email=doc["usuarioEmail"],
                materia=doc["materia"],
                assunto=doc["assunto"],
                mongo_id=mongo_id,
                descricao=doc.get("descricao"),
                tipo=doc.get("tipo"),
                dificuldade=doc.get("dificuldade"),
                quantidadeErros=doc.get("quantidadeErros"),
                status=doc.get("status"),
            )
            tx.run(CYPHER_TAGS, mongo_id=mongo_id, tags=doc.get("tags", []))
            carregados += 1

        for disciplina, base, dependente in PRE_REQUISITOS:
            tx.run(
                CYPHER_PRE_REQUISITO,
                disciplina=disciplina,
                base=base,
                dependente=dependente,
            )

        return {"erros_carregados": carregados, "erros_ignorados": ignorados}

    # ---------------------------------------------------------
    # RESUMO: quantos nós e relacionamentos existem, por tipo
    # ---------------------------------------------------------
    def resumo(self) -> dict:
        with self.driver.session() as sessao:
            nos = {
                linha["tipo"]: linha["total"]
                for linha in sessao.run(
                    "MATCH (n) RETURN labels(n)[0] AS tipo, count(*) AS total "
                    "ORDER BY tipo"
                )
            }
            relacionamentos = {
                linha["tipo"]: linha["total"]
                for linha in sessao.run(
                    "MATCH ()-[r]->() RETURN type(r) AS tipo, count(*) AS total "
                    "ORDER BY tipo"
                )
            }
        return {"nos": nos, "relacionamentos": relacionamentos}

    # ---------------------------------------------------------
    # PRÉ-REQUISITOS: navega um salto nos dois sentidos da relação
    # ---------------------------------------------------------
    def pre_requisitos(self, assunto: str) -> list:
        # toLower nos dois lados: "mongodb" encontra "MongoDB".
        # Pode voltar mais de uma linha se o mesmo nome existir em
        # disciplinas diferentes (por isso o Assunto é único por nome + disciplina).
        consulta = """
        MATCH (a:Assunto)
        WHERE toLower(a.nome) = toLower($assunto)
        OPTIONAL MATCH (base:Assunto)-[:PRE_REQUISITO_DE]->(a)
        OPTIONAL MATCH (a)-[:PRE_REQUISITO_DE]->(depende:Assunto)
        RETURN a.nome AS assunto,
               a.disciplina AS disciplina,
               collect(DISTINCT base.nome) AS pre_requisitos,
               collect(DISTINCT depende.nome) AS liberam
        """
        with self.driver.session() as sessao:
            return [linha.data() for linha in sessao.run(consulta, assunto=assunto)]
# ---------------------------------------------------------
    # SUGESTÕES: assuntos em que o usuário provavelmente vai errar
    # ---------------------------------------------------------
    def sugestoes(self, email: str) -> list:
        consulta = """
        // 1) Outros usuários que erraram nos MESMOS assuntos que eu
        MATCH (eu:Usuario {email: $email})-[:COMETEU]->(:Erro)-[:SOBRE]->(comum:Assunto)
              <-[:SOBRE]-(:Erro)<-[:COMETEU]-(outro:Usuario)
        WHERE outro <> eu

        // 2) Quantos assuntos cada um tem em comum comigo
        //    (quanto mais parecido comigo, mais peso ele tem)
        WITH eu, outro, count(DISTINCT comum) AS emComum

        // 3) O que mais esses usuários erraram...
        MATCH (outro)-[:COMETEU]->(:Erro)-[:SOBRE]->(sugestao:Assunto)

        // 4) ...que eu ainda NÃO errei
        WHERE NOT (eu)-[:COMETEU]->(:Erro)-[:SOBRE]->(sugestao)

        // DISTINCT: se o outro errou o mesmo assunto 2 vezes, conta só 1
        WITH DISTINCT outro, emComum, sugestao

        // 5) Junta tudo por assunto sugerido e soma os pesos
        RETURN sugestao.nome AS assunto,
               sugestao.disciplina AS disciplina,
               collect(DISTINCT outro.email) AS usuarios_parecidos,
               sum(emComum) AS relevancia
        ORDER BY relevancia DESC, assunto
        """
        with self.driver.session() as sessao:
            return [linha.data() for linha in sessao.run(consulta, email=email)]
