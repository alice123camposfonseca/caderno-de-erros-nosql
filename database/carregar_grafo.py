"""
Carrega no Neo4j os erros que estão no MongoDB.

Ideia central (persistência poliglota):
- MongoDB = fonte da verdade. Guarda o erro com as revisões EMBUTIDAS (agregado).
- Neo4j   = visão voltada a RELACIONAMENTOS entre erros, assuntos,
            disciplinas e palavras-chave.

Cada nó Erro guarda o "mongo_id" para voltar ao documento completo.
O script apaga o grafo e recria tudo, então pode ser executado
quantas vezes quiser sem duplicar nada.
"""
import os

from dotenv import load_dotenv
from neo4j import GraphDatabase
from pymongo import MongoClient

load_dotenv()

# ---------- Conexões ----------
mongo_uri = os.getenv("MONGODB_URI")
neo4j_uri = os.getenv("NEO4J_URI")
neo4j_usuario = os.getenv("NEO4J_USERNAME")
neo4j_senha = os.getenv("NEO4J_PASSWORD")

if not (mongo_uri and neo4j_uri and neo4j_usuario and neo4j_senha):
    raise ValueError("Confira MONGODB_URI e NEO4J_* no arquivo .env")

mongo = MongoClient(mongo_uri)
colecao = mongo["caderno_erros"]["erros"]

driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_usuario, neo4j_senha))
driver.verify_connectivity()

# ---------- Relação PRE_REQUISITO_DE ----------
# Não existe no MongoDB: é conhecimento sobre os assuntos. Lista manual
# e pequena, só para o grafo ter caminhos entre assuntos.
# Formato: (disciplina, assunto_base, assunto_que_depende_dele)
PRE_REQUISITOS = [
    # Matemática: Operações básicas -> Produtos notáveis -> Fatoração -> Equações
    ("Matemática", "Operações básicas", "Produtos notáveis"),
    ("Matemática", "Produtos notáveis", "Fatoração"),
    ("Matemática", "Fatoração", "Equações do segundo grau"),
    # Programação Python: Variáveis -> Condicionais -> Repetição
    ("Programação Python", "Variáveis", "Estruturas condicionais"),
    ("Programação Python", "Estruturas condicionais", "Estruturas de repetição"),
    # Banco de Dados NoSQL: Modelo de dados -> MongoDB -> (Documentos embutidos, Índices)
    ("Banco de Dados NoSQL", "Modelo de dados", "MongoDB"),
    ("Banco de Dados NoSQL", "MongoDB", "Documentos embutidos"),
    ("Banco de Dados NoSQL", "MongoDB", "Índices"),
    # Estatística: Frações -> Média aritmética -> Medidas de tendência central
    ("Estatística", "Frações", "Média aritmética"),
    ("Estatística", "Média aritmética", "Medidas de tendência central"),
]

# ---------- Consultas Cypher ----------
# MERGE = "cria se não existir, senão reutiliza". É ele que faz
# duas tags iguais virarem o mesmo nó.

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

with driver.session() as sessao:
    # Começa do zero (as constraints continuam existindo)
    sessao.run("MATCH (n) DETACH DELETE n")

    carregados = 0
    ignorados = 0

    for doc in colecao.find():
        # Sem usuário não há como ligar o erro a alguém
        if not doc.get("usuarioEmail"):
            ignorados += 1
            continue

        mongo_id = str(doc["_id"])  # ObjectId -> texto

        sessao.run(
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
        sessao.run(CYPHER_TAGS, mongo_id=mongo_id, tags=doc.get("tags", []))
        carregados += 1

    for disciplina, base, dependente in PRE_REQUISITOS:
        sessao.run(
            CYPHER_PRE_REQUISITO,
            disciplina=disciplina,
            base=base,
            dependente=dependente,
        )

    print(f"Erros carregados no grafo: {carregados}")
    print(f"Erros ignorados (sem usuarioEmail): {ignorados}")

    print("\nNós por tipo:")
    for linha in sessao.run(
        "MATCH (n) RETURN labels(n)[0] AS tipo, count(*) AS total ORDER BY tipo"
    ):
        print(f"- {linha['tipo']}: {linha['total']}")

    print("\nRelacionamentos por tipo:")
    for linha in sessao.run(
        "MATCH ()-[r]->() RETURN type(r) AS tipo, count(*) AS total ORDER BY tipo"
    ):
        print(f"- {linha['tipo']}: {linha['total']}")

driver.close()
mongo.close()
print("\nProcesso finalizado!")
