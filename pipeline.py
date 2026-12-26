"""Pipeline MVP de inteligência de território para prospecção.

Camada pública de demonstração: usa apenas dados fictícios.
Fluxo: descoberta (arquivo de entrada) -> limpeza/deduplicação ->
classificação explicável -> fila priorizada -> medição com rótulos.
"""
import csv
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path

BASE = Path(__file__).parent
ENTRADA = BASE / "lojas_exemplo.csv"
ROTULOS = BASE / "rotulos_exemplo.csv"
BANCO = BASE / "territorio.db"
FILA = BASE / "fila_priorizada.csv"
RELATORIO = BASE / "relatorio_medicao.json"

TERMOS_EXCLUSIVA = ["moto eletrica", "motos eletricas", "autopropelido",
                    "mobilidade eletrica", "scooter eletrica", "e-bike",
                    "bike eletrica", "veiculos eletricos"]
TERMOS_ADJACENTE = ["bicicleta", "bike", "motopecas", "moto pecas",
                    "oficina", "eletronicos", "celular"]
TERMOS_FORA = ["supermercado", "farmacia", "restaurante", "padaria",
               "roupa", "calcado", "pet shop"]


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto.lower()).strip()


def chave_dedupe(nome, endereco):
    return normalizar(nome) + "|" + normalizar(endereco)


def classificar(loja):
    """Regra v1 explicável. Retorna classe, atributos, notas e motivos."""
    texto = normalizar(loja["nome"] + " " + loja["categoria"] + " " + loja["descricao"])
    motivos = []

    exclusiva = [t for t in TERMOS_EXCLUSIVA if t in texto]
    adjacente = [t for t in TERMOS_ADJACENTE if t in texto]
    fora = [t for t in TERMOS_FORA if t in texto]
    so_oficina = "oficina" in texto and not exclusiva and "loja" not in texto

    # Regra v2 (decisão do Regis, 24/12/2026): loja de bicicleta que vende
    # bike elétrica depende do peso disso no mix. Sem evidência de mix
    # predominante, entra como adjacente com confiança menor, não exclusiva.
    loja_bike = "bicicleta" in texto or "loja de bike" in texto
    so_bike_eletrica = exclusiva == ["bike eletrica"] or exclusiva == ["e-bike"]
    if exclusiva and loja_bike and so_bike_eletrica:
        classe = "adjacente_watchlist"
        aderencia = 45
        motivos.append("loja de bicicleta com bike elétrica: depende do mix, revisar")
    elif exclusiva:
        classe = "exclusiva_segmento"
        aderencia = 70 + min(20, 10 * len(exclusiva))
        motivos.append("termos do segmento: " + ", ".join(exclusiva))
    elif so_oficina:
        classe = "so_oficina"
        aderencia = 20
        motivos.append("oficina sem venda aparente do segmento")
    elif adjacente and not fora:
        classe = "adjacente_watchlist"
        aderencia = 40
        motivos.append("termos adjacentes: " + ", ".join(adjacente))
    else:
        classe = "fora_segmento"
        aderencia = 5
        motivos.append("sem sinal do segmento")

    franquia = "franquia" in texto or "autorizada" in texto
    if franquia:
        aderencia -= 25
        motivos.append("franquia/autorizada: sinal negativo para revenda nova")
    vende_revenda = "atacado" in texto or "revenda" in texto
    if vende_revenda:
        aderencia -= 20
        motivos.append("vende para revenda: concorrente potencial")

    contactabilidade = 0
    if loja["telefone_publico"]:
        contactabilidade += 50
        motivos.append("telefone público")
    if loja["instagram"]:
        contactabilidade += 30
        motivos.append("instagram público")
    if loja["site"]:
        contactabilidade += 20
        motivos.append("site público")

    momento = 0
    if loja["anuncio_ativo"] == "sim":
        momento += 40
        motivos.append("anúncio ativo recente")
    avaliacoes = int(loja["avaliacoes"] or 0)
    if avaliacoes >= 100:
        momento += 30
        motivos.append("muitas avaliações")
    elif avaliacoes >= 20:
        momento += 15
        motivos.append("avaliações moderadas")
    if loja["abertura_recente"] == "sim":
        momento += 30
        motivos.append("sinal de abertura recente")

    evidencias = sum(1 for campo in ["descricao", "site", "instagram"]
                     if loja[campo]) + (1 if exclusiva else 0)
    confianca = {0: "baixa", 1: "baixa", 2: "media", 3: "alta", 4: "alta"}[evidencias]

    prioridade = round(0.6 * aderencia + 0.2 * contactabilidade + 0.2 * momento, 1)
    return {
        "classe": classe,
        "franquia": int(franquia),
        "vende_revenda": int(vende_revenda),
        "aderencia": aderencia,
        "contactabilidade": contactabilidade,
        "momento": momento,
        "confianca": confianca,
        "prioridade": prioridade,
        "motivos": "; ".join(motivos),
    }


def criar_banco(con):
    con.executescript("""
    DROP TABLE IF EXISTS lojas;
    DROP TABLE IF EXISTS rotulos;
    CREATE TABLE lojas (
        id INTEGER PRIMARY KEY,
        nome TEXT, categoria TEXT, descricao TEXT, endereco TEXT,
        cidade TEXT, telefone_publico TEXT, instagram TEXT, site TEXT,
        avaliacoes INTEGER, anuncio_ativo TEXT, abertura_recente TEXT,
        fonte TEXT, coletado_em TEXT, chave_dedupe TEXT UNIQUE,
        classe TEXT, franquia INTEGER, vende_revenda INTEGER,
        aderencia REAL, contactabilidade REAL, momento REAL,
        confianca TEXT, prioridade REAL, motivos TEXT
    );
    CREATE TABLE rotulos (
        loja_id INTEGER, rotulo TEXT, rotulado_por TEXT,
        rotulado_em TEXT, motivo TEXT
    );
    """)


def main():
    with open(ENTRADA, newline="", encoding="utf-8") as f:
        brutas = list(csv.DictReader(f))

    vistas = {}
    duplicadas = 0
    for loja in brutas:
        chave = chave_dedupe(loja["nome"], loja["endereco"])
        if chave in vistas:
            duplicadas += 1
            continue
        vistas[chave] = loja

    con = sqlite3.connect(BANCO)
    criar_banco(con)
    for chave, loja in vistas.items():
        r = classificar(loja)
        con.execute(
            """INSERT INTO lojas (nome,categoria,descricao,endereco,cidade,
               telefone_publico,instagram,site,avaliacoes,anuncio_ativo,
               abertura_recente,fonte,coletado_em,chave_dedupe,classe,
               franquia,vende_revenda,aderencia,contactabilidade,momento,
               confianca,prioridade,motivos)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (loja["nome"], loja["categoria"], loja["descricao"], loja["endereco"],
             loja["cidade"], loja["telefone_publico"], loja["instagram"],
             loja["site"], int(loja["avaliacoes"] or 0), loja["anuncio_ativo"],
             loja["abertura_recente"], loja["fonte"], loja["coletado_em"], chave,
             r["classe"], r["franquia"], r["vende_revenda"], r["aderencia"],
             r["contactabilidade"], r["momento"], r["confianca"],
             r["prioridade"], r["motivos"]))
    con.commit()

    fila = con.execute(
        """SELECT id,nome,cidade,classe,prioridade,aderencia,contactabilidade,
                  momento,confianca,motivos FROM lojas
           ORDER BY prioridade DESC""").fetchall()

    with open(FILA, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["posicao", "id", "nome", "cidade", "classe", "prioridade",
                    "aderencia", "contactabilidade", "momento", "confianca", "motivos"])
        for i, linha in enumerate(fila, 1):
            w.writerow([i, *linha])

    relatorio = {
        "entrada_bruta": len(brutas),
        "duplicadas_removidas": duplicadas,
        "lojas_unicas": len(vistas),
        "classes": dict(Counter(l[3] for l in fila)),
    }

    if ROTULOS.exists():
        with open(ROTULOS, newline="", encoding="utf-8") as f:
            rotulos = {int(r["loja_id"]): r for r in csv.DictReader(f)}
        for loja_id, r in rotulos.items():
            con.execute("INSERT INTO rotulos VALUES (?,?,?,?,?)",
                        (loja_id, r["rotulo"], r["rotulado_por"],
                         r["rotulado_em"], r["motivo"]))
        con.commit()
        top20 = [l[0] for l in fila[:20]]
        rotulados_top20 = [i for i in top20 if i in rotulos]
        certas = sum(1 for i in rotulados_top20
                     if rotulos[i]["rotulo"] == "loja_certa")
        relatorio["medicao"] = {
            "top20_rotulados": len(rotulados_top20),
            "loja_certa_no_top20": certas,
            "criterio_aprovacao": "pelo menos 14 de 20",
            "aprovado": certas >= 14 if len(rotulados_top20) == 20 else None,
            "observacao": "amostra fictícia de demonstração" ,
        }

    RELATORIO.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    print("\nTop 10 da fila:")
    for i, linha in enumerate(fila[:10], 1):
        print(f"{i:2d}. {linha[1]} | {linha[3]} | prioridade {linha[4]} | confiança {linha[8]}")


if __name__ == "__main__":
    main()
