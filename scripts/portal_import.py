#!/usr/bin/env python3
"""
Portal de Contratos · itens e nº de aditivos do Portal da Transparência (sistema KBF).

Uso:  python3 scripts/portal_import.py <resultcontratos.json | ""> data/contratos.json data/itens.json

Fonte: exportação do Portal da Transparência mantida por Sergio Carneiro
(github.com/sergiocarneiro-adm/contratostx, dados/resultcontratos.json), coletada com
navegador comum e uma pessoa acompanhando. A rotina baixa a versão mais recente a cada
execução; se o download falhar, reaplica a última leitura guardada em data/portal.json.

Regras:
  - itens do contrato: o ideal é o Portal da Transparência bater com o contrato assinado. Quando
    não bate (lista cortada nos 17 primeiros itens, soma diferente do valor, ou preço/quantidade
    diferente do Anexo I) e o PDF do contrato no PNCP fecha, vale o PDF (decisão do Departamento
    de Contratos, 29/12/2026). Sem PDF que feche, fica o portal, com aviso na ficha;
  - vale para vigentes e encerrados;
  - guarda, para conferência, o nº de aditivos, a situação e o valor que constam no portal.
"""
import sys, os, re, glob, json, unicodedata, datetime as dt

PASTA_ITENS = "data/itens"
RESUMO = "data/portal.json"


def num(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return float(s.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def chave(n):
    m = re.match(r"^\s*(\d)\s*-\s*0*(\d+)\s*-\s*(\d{4})", n or "")
    return f"{m[1]}-{int(m[2])}-{m[3]}" if m else None


def palavras(nome):
    s = "".join(c for c in unicodedata.normalize("NFD", (nome or "").upper()) if unicodedata.category(c) != "Mn")
    s = re.sub(r"\b(LTDA|EIRELI|ME|EPP|S/?A|CIA|COMERCIO|SERVICOS?|DE|DA|DO|DOS|DAS|E)\b", " ", s)
    return set(re.findall(r"[A-Z0-9]{3,}", s))


def parecido(a, b):
    sa, sb = palavras(a), palavras(b)
    return bool(sa and sb) and len(sa & sb) / min(len(sa), len(sb)) >= 0.5


def data_iso(s):
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", s or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def ler_portal(caminho, base):
    """Converte a exportação para {n: resumo + itens}, casando com os contratos da planilha."""
    bruto = json.load(open(caminho, encoding="utf-8"))
    lista = bruto.get("contratos", bruto if isinstance(bruto, list) else [])
    por_chave = {}
    for x in lista:
        k = chave(x.get("numero"))
        if k:
            por_chave.setdefault(k, []).append(x)
    out = {}
    for r in base["vigentes"] + base["encerrados"]:
        if not r.get("seq"):
            continue
        cands = por_chave.get(f"{r['un']}-{int(r['seq'])}-{r['ano']}")
        if not cands:
            continue
        x = next((c for c in cands if parecido(c.get("contratado"), r.get("cr"))), None) \
            or next((c for c in cands if c.get("itens")), cands[0])
        itens = []
        for i in x.get("itens") or []:
            per = num(i.get("periodicidade"))
            prod = re.sub(r"\s+", " ", i.get("descricao") or "").strip()
            if per and per > 1:
                prod += f" · periodicidade {per:g}"
            lote = (i.get("lote") or "").strip()
            itens.append({"prod": prod, "un": "", "qtd": num(i.get("quantidade")),
                          "unit": num(i.get("valor_unitario")), "total": num(i.get("valor_total")),
                          "lote": "" if lote.upper() in ("S/L", "SL", "-") else lote})
        out[r["n"]] = {
            "adt": int(num(x.get("aditivos")) or 0),
            "sit": (x.get("situacao") or "").strip(),
            "v": num(x.get("valor")),
            "ini": data_iso(x.get("inicio_vigencia")),
            "fim": data_iso(x.get("fim_vigencia")),
            "cr": x.get("contratado"),
            "chave": x.get("chave_portal"),
            "itens": itens,
        }
    return out


def main(fonte, src_base, dest_itx):
    base = json.load(open(src_base, encoding="utf-8"))
    itx = json.load(open(dest_itx, encoding="utf-8")) if os.path.exists(dest_itx) else {"contratos": {}}
    contratos = itx.setdefault("contratos", {})

    if fonte and os.path.exists(fonte):
        dados = ler_portal(fonte, base)
        resumo = {"lido": dt.datetime.now().isoformat(timespec="minutes"),
                  "fonte": "Portal da Transparência (exportação de github.com/sergiocarneiro-adm/contratostx)",
                  "contratos": {n: {k: v for k, v in d.items() if k != "itens"} | {"qi": len(d["itens"]),
                                "ti": round(sum(i["total"] or 0 for i in d["itens"]), 2)}
                                for n, d in dados.items()}}
        os.makedirs(PASTA_ITENS, exist_ok=True)
        for n, d in dados.items():
            if d["itens"]:
                json.dump(d["itens"], open(os.path.join(PASTA_ITENS, f"portal-{n}.json"), "w", encoding="utf-8"),
                          ensure_ascii=False, separators=(",", ":"))
        json.dump(resumo, open(RESUMO, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print(f"Portal da Transparência: {len(dados)} contratos da planilha encontrados na exportação")
    elif os.path.exists(RESUMO):
        resumo = json.load(open(RESUMO, encoding="utf-8"))
        print("Exportação indisponível; reaplicando a última leitura de", resumo.get("lido"))
    else:
        print("Sem exportação do Portal da Transparência; nada a fazer.")
        return

    def perto(a, b, tol=0.01):
        return a is not None and b is not None and abs(a - b) <= max(1.0, abs(b) * tol)

    def iguais(a, b):
        return a is not None and b is not None and abs(a - b) <= max(0.011, abs(b) * 0.002)

    def batem_um_a_um(P, D):
        if len(P) != len(D):
            return False
        livres = list(range(len(D)))
        for a in P:
            j = next((j for j in livres if iguais(a.get("qtd"), D[j].get("qtd")) and iguais(a.get("unit"), D[j].get("unit"))), None)
            if j is None:
                return False
            livres.remove(j)
        return True

    valor = {r["n"]: r.get("v") for r in base["vigentes"] + base["encerrados"]}
    pdf = {}
    for f in glob.glob("data/pncp_anexos/*.json"):
        m = json.load(open(f, encoding="utf-8"))
        ct = m.get("contrato") or {}
        if m.get("contrato_n") and ct.get("st") == "ok" and ct.get("itens"):
            pdf[m["contrato_n"]] = ct
    for c in contratos.values():
        c.pop("aviso_itens", None)

    usados = pelo_pdf = 0
    for n, p in resumo["contratos"].items():
        c = contratos.get(n)
        if c is None:
            c = contratos[n] = {"fonte": "Portal da Transparência", "lido": resumo["lido"], "aditivos": []}
        c["portal"] = {"adt": p["adt"], "sit": p["sit"], "v": p["v"], "lido": resumo["lido"][:10]}
        arq = os.path.join(PASTA_ITENS, f"portal-{n}.json")
        if p["qi"] and os.path.exists(arq):
            P = json.load(open(arq, encoding="utf-8"))
            V = valor.get(n)
            cortado = len(P) == 17 and p.get("v") and p["ti"] < p["v"] * 0.99
            portal_ok = not cortado and (V is None or perto(p["ti"], V))
            ct = pdf.get(n)
            D = (ct or {}).get("itens") or []
            sd = round(sum(x.get("total") or 0 for x in D), 2)
            td = (ct or {}).get("total_doc")
            pdf_ok = bool(D) and (perto(sd, td) if td else perto(sd, V))
            diverge = bool(D) and len(P) == len(D) and not batem_um_a_um(P, D)
            # o PDF já está no arquivo do site quando pncp_anexos.py o aplicou (fonte "PDF do contrato")
            if pdf_ok and (not portal_ok or diverge) and c.get("fonte_itens") == "PDF do contrato":
                motivo = ("o portal trouxe só os 17 primeiros itens" if cortado else
                          "o portal tem preço ou quantidade diferente do contrato" if diverge else
                          "os itens do portal não somam o valor do contrato")
                c["aviso_itens"] = f"Os itens do Portal da Transparência não batem com o contrato assinado ({motivo}). Por isso aqui estão os itens do Anexo I do contrato."
                pelo_pdf += 1
                continue
            with open(os.path.join(PASTA_ITENS, n + ".json"), "w", encoding="utf-8") as out:
                json.dump(P, out, ensure_ascii=False, separators=(",", ":"))
            c["fonte_itens"], c["qi"], c["ti"] = "Portal da Transparência", p["qi"], p["ti"]
            if cortado:
                c["aviso_itens"] = "O Portal da Transparência trouxe só os 17 primeiros itens deste contrato: a lista está incompleta."
            elif diverge:
                c["aviso_itens"] = "Os itens do Portal da Transparência têm preço ou quantidade diferente do Anexo I do contrato no PNCP. Confira."
            usados += 1
    json.dump(itx, open(dest_itx, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"Itens do Portal da Transparência aplicados em {usados} contratos; "
          f"{pelo_pdf} ficaram com o Anexo I do contrato (PDF) porque o portal não bate")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
