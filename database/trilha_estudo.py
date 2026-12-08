import os
import sys

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

neo4j_uri = os.getenv("NEO4J_URI")
neo4j_usuario = os.getenv("NEO4J_USERNAME")
neo4j_senha = os.getenv("NEO4J_PASSWORD")

if not (neo4j_uri and neo4j_usuario and neo4j_senha):
    raise ValueError("Confira NEO4J_URI, NEO4J_USERNAME e NEO4J_PASSWORD no arquivo .env")

# E-mail vem da linha de comando; se não vier, usa a Ana
email = sys.argv[1] if len(sys.argv) > 1 else "ana@email.com"

CYPHER_TRILHA = """
// 1) Assuntos em que o usuário tem erro (o "destino" de cada trilha)
MATCH (u:Usuario {email: $email})-[:COMETEU]->(:Erro)-[:SOBRE]->(alvo:Assunto)
WITH DISTINCT u, alvo

// 2) Assunto mais básico da mesma disciplina: ninguém é pré-requisito dele
MATCH (raiz:Assunto {disciplina: alvo.disciplina})
WHERE NOT ()-[:PRE_REQUISITO_DE]->(raiz)
AND raiz <> alvo   // se o próprio assunto já é o mais básico, não há caminho

// 3) ALGORITMO: caminho mais curto da raiz até o assunto com erro,
//    seguindo os pré-requisitos (de 1 até 10 níveis)
MATCH caminho = shortestPath((raiz)-[:PRE_REQUISITO_DE*1..10]->(alvo))

// 4) Para cada assunto do caminho: o usuário também errou nele?
WITH alvo, [n IN nodes(caminho) | {
         assunto: n.nome,
         errou: EXISTS { (u)-[:COMETEU]->(:Erro)-[:SOBRE]->(n) }
     }] AS trilha

// 5) Comece pelo PRIMEIRO passo da trilha em que o usuário errou
RETURN alvo.disciplina AS disciplina,
       alvo.nome AS assunto,
       trilha,
       [passo IN trilha WHERE passo.errou][0].assunto AS comece_por
ORDER BY disciplina, assunto
"""

driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_usuario, neo4j_senha))
driver.verify_connectivity()

with driver.session() as sessao:
    resultado = [linha.data() for linha in sessao.run(CYPHER_TRILHA, email=email)]

driver.close()

print(f"Trilha de estudo de {email}\n")

if not resultado:
    print("Nenhuma trilha encontrada (o usuário não tem erros em assuntos com pré-requisitos).")

for item in resultado:
    # Monta "A -> B [ERROU] -> C"
    passos = []
    for passo in item["trilha"]:
        texto = passo["assunto"]
        if passo["errou"]:
            texto += " [ERROU]"
        passos.append(texto)

    print(f"{item['disciplina']} - {item['assunto']}")
    print("   " + " -> ".join(passos))

    if item["comece_por"] == item["assunto"]:
        print("   Nenhum pré-requisito com erro: revise o próprio assunto.\n")
    else:
        print(f"   Comece revisando por: {item['comece_por']}\n")

print("Processo finalizado!")
