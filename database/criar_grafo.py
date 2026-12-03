"""
Cria a estrutura do grafo no Neo4j (constraints de unicidade).

No Neo4j não existe "CREATE TABLE": os nós e relacionamentos surgem
quando inserimos dados. Mas podemos (e devemos) definir CONSTRAINTS,
que garantem que não existam nós duplicados e criam um índice
automaticamente (deixando o MERGE da carga mais rápido).

Pode ser executado várias vezes: o "IF NOT EXISTS" evita erro.
"""
import os

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

uri = os.getenv("NEO4J_URI")
usuario = os.getenv("NEO4J_USERNAME")
senha = os.getenv("NEO4J_PASSWORD")

if not (uri and usuario and senha):
    raise ValueError("Defina NEO4J_URI, NEO4J_USERNAME e NEO4J_PASSWORD no .env")

# Uma constraint por tipo de nó.
CONSTRAINTS = [
    # Um usuário por e-mail
    "CREATE CONSTRAINT usuario_email IF NOT EXISTS "
    "FOR (u:Usuario) REQUIRE u.email IS UNIQUE",

    # Cada Erro aponta para UM documento do MongoDB (guardamos o _id dele)
    "CREATE CONSTRAINT erro_mongo_id IF NOT EXISTS "
    "FOR (e:Erro) REQUIRE e.mongo_id IS UNIQUE",

    # Uma disciplina por nome
    "CREATE CONSTRAINT disciplina_nome IF NOT EXISTS "
    "FOR (d:Disciplina) REQUIRE d.nome IS UNIQUE",

    # Uma palavra-chave por nome: dois erros com a tag "MongoDB"
    # apontam para o MESMO nó, e é isso que os conecta no grafo
    "CREATE CONSTRAINT palavra_chave_nome IF NOT EXISTS "
    "FOR (p:PalavraChave) REQUIRE p.nome IS UNIQUE",

    # Identidade composta do Assunto: (nome + disciplina).
    # Assim "Introdução" de Python e "Introdução" de Estatística
    # são assuntos diferentes.
    "CREATE CONSTRAINT assunto_unico IF NOT EXISTS "
    "FOR (a:Assunto) REQUIRE (a.nome, a.disciplina) IS UNIQUE",
]

driver = GraphDatabase.driver(uri, auth=(usuario, senha))
driver.verify_connectivity()
print("Conexão com Neo4j realizada com sucesso!")

with driver.session() as sessao:
    for comando in CONSTRAINTS:
        sessao.run(comando)

    print("\nConstraints existentes:")
    for linha in sessao.run("SHOW CONSTRAINTS"):
        print(f"- {linha['name']}")

driver.close()
print("\nProcesso finalizado!")
