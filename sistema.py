"""Sistema de trading BTC/EUR em modo SIMULADO. Não tem chaves nem envia ordens reais.

py sistema.py            corre os agentes uma vez (preços reais da Kraken)
py sistema.py teste      corre as mesmas regras sobre o histórico 2016-2026
py sistema.py retomar    volta a ligar depois de uma paragem por perdas
"""
import datetime as dt, json, os, sys, urllib.request
from pathlib import Path

BASE = Path(__file__).parent
ESTADO = BASE / "dados" / "estado.json"
RELATORIO = BASE / "RELATORIO.md"
PRINCIPAL = BASE / "dados" / "principal.json"  # o mesmo resumo, para a página
UTC = dt.timezone.utc


# --- Agente 1: Dados. Recusa dados velhos, com falhas ou absurdos.
def validar(velas, hoje):
    if len(velas) < 250:
        raise ValueError("histórico insuficiente")
    for (d0, p0), (d1, p1) in zip(velas, velas[1:]):
        if (d1 - d0).days != 1:
            raise ValueError(f"falta de dados entre {d0} e {d1}")
        if p1 <= 0 or not 0.4 < p1 / p0 < 2.5:
            raise ValueError(f"preço suspeito em {d1}: {p1}")
    if (hoje - velas[-1][0]).days != 1:
        raise ValueError(f"dados desatualizados: último fecho {velas[-1][0]}")
    return velas


def kraken(caminho):
    with urllib.request.urlopen("https://api.kraken.com/0/public/" + caminho, timeout=30) as r:
        j = json.load(r)
    if j["error"]:
        raise ValueError(f"Kraken: {j['error']}")
    return j["result"]


def obter_dados(agora):
    res = kraken("OHLC?pair=XBTEUR&interval=1440")
    hoje = agora.date()
    velas = [(dt.datetime.fromtimestamp(v[0], UTC).date(), float(v[4])) for v in res["XXBTZEUR"]]
    velas = validar([v for v in velas if v[0] < hoje], hoje)  # a vela de hoje ainda não fechou
    t = kraken("Ticker?pair=XBTEUR")["XXBTZEUR"]
    return velas, float(t["a"][0]), float(t["b"][0])


# --- Agente 2: Analista. Diz se quer estar dentro (True) ou fora (False).
def analista(fechos, dentro, cfg):
    media = sum(fechos[-cfg["media_dias"]:]) / cfg["media_dias"]
    if fechos[-1] > media * (1 + cfg["banda"]):
        return True, media
    if fechos[-1] < media * (1 - cfg["banda"]):
        return False, media
    return dentro, media


# --- Agente 3: Risco. Tem a última palavra.
def risco(e, valor, cfg):
    e["pico"] = max(e["pico"], valor)
    if valor <= e["pico"] * (1 - cfg["paragem_queda"]):
        e["parado"] = True
    return not e["parado"]


# --- Agente 4: Executor simulado. Compra ao ask, vende ao bid, paga comissão.
def executor(e, querer, ask, bid, data, cfg):
    dentro = e["btc"] > 0
    if querer and not dentro:
        gasto = e["eur"] * cfg["exposicao_maxima"]
        e["btc"] = gasto * (1 - cfg["comissao"]) / ask
        e["eur"] -= gasto
        ordem = {"data": str(data), "tipo": "COMPRA", "eur": round(gasto, 2), "preco": ask}
    elif dentro and not querer:
        receb = e["btc"] * bid * (1 - cfg["comissao"])
        e["eur"] += receb
        e["btc"] = 0.0
        ordem = {"data": str(data), "tipo": "VENDA", "eur": round(receb, 2), "preco": bid}
    else:
        return None
    e["ordens"].append(ordem)
    return ordem


def novo_estado(cfg, data, ask):
    c = cfg["capital_simulado_eur"]
    gasto = c * cfg["exposicao_maxima"]
    return {"inicio": str(data), "eur": float(c), "btc": 0.0, "pico": float(c), "parado": False,
            "semana": None, "ordens": [],
            "ref_eur": c - gasto, "ref_btc": gasto * (1 - cfg["comissao"]) / ask}


def passo(e, fechos, ask, bid, data, cfg):
    """Um dia: risco todos os dias, sinal uma vez por semana. Usado ao vivo E no teste histórico."""
    dentro = e["btc"] > 0
    pode = risco(e, e["eur"] + e["btc"] * bid, cfg)
    semana = "%d-%02d" % data.isocalendar()[:2]
    querer = dentro
    if semana != e["semana"]:
        querer, _ = analista(fechos, dentro, cfg)
        e["semana"] = semana
    return executor(e, querer and pode, ask, bid, data, cfg)


# --- Agente 5: Auditor. Compara com simplesmente comprar e não mexer.
def auditor(e, velas, ask, bid, ordem, agora, cfg):
    valor = e["eur"] + e["btc"] * bid
    ref = e["ref_eur"] + e["ref_btc"] * bid
    c = cfg["capital_simulado_eur"]
    _, media = analista([p for _, p in velas], False, cfg)
    estado = "PARADO POR PERDAS" if e["parado"] else "DENTRO (BTC)" if e["btc"] else "FORA (euros)"
    acao = f"{ordem['tipo']} simulada de {ordem['eur']:.2f} €" if ordem else "nenhuma"
    linhas = [
        "# Relatório (dinheiro simulado)", "",
        f"Atualizado: {agora:%Y-%m-%d %H:%M} UTC · a correr desde {e['inicio']}", "",
        "| | |", "|---|---|",
        f"| Posição | {estado} |", f"| Ação hoje | {acao} |",
        f"| Valor da carteira | {valor:.2f} € ({valor / c - 1:+.1%}) |",
        f"| Comprar metade e não mexer | {ref:.2f} € ({ref / c - 1:+.1%}) |",
        f"| BTC, último fecho | {velas[-1][1]:,.0f} € |",
        f"| Média de {cfg['media_dias']} dias | {media:,.0f} € |",
        f"| Compra acima de | {media * (1 + cfg['banda']):,.0f} € |",
        f"| Vende abaixo de | {media * (1 - cfg['banda']):,.0f} € |",
        f"| Ordens até hoje | {len(e['ordens'])} |", "", "## Últimas ordens", ""]
    linhas += [f"- {o['data']} {o['tipo']} {o['eur']:.2f} € a {o['preco']:,.0f} €" for o in e["ordens"][-10:]] or ["Nenhuma."]
    return "\n".join(linhas) + "\n"


def gravar(caminho, texto):
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, caminho)


def teste(cfg, inicio, fim):
    velas = [(dt.datetime.fromtimestamp(v[0], UTC).date(), v[4])
             for v in json.loads((BASE / "dados" / "btc_eur_diario.json").read_text())]
    precos = [p for _, p in velas]
    e, pico, queda, parou = None, 0, 0, None
    s = cfg["derrapagem_teste"]
    for i in range(cfg["media_dias"], len(velas)):
        data = velas[i][0]
        if not inicio <= data <= fim:
            continue
        p = precos[i - 1]  # negoceia ao preço do fecho anterior, o último conhecido
        e = e or novo_estado(cfg, data, p * (1 + s))
        passo(e, precos[:i], p * (1 + s), p * (1 - s), data, cfg)
        if e["parado"] and not parou:
            parou = data
        v = e["eur"] + e["btc"] * precos[i]
        pico = max(pico, v)
        queda = min(queda, v / pico - 1)
    c = cfg["capital_simulado_eur"]
    ref = e["ref_eur"] + e["ref_btc"] * precos[i]  # só é usado quando fim == último dia
    return {"final": v / c, "queda": queda, "ordens": len(e["ordens"]), "parou": parou, "ref": ref / c}


def main():
    if sys.stdout:  # na tarefa agendada não há janela
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    cmd = sys.argv[1] if len(sys.argv) > 1 else "correr"
    if cmd == "teste":
        D = dt.date
        for a, b in ((D(2016, 1, 1), D(2021, 12, 31)), (D(2022, 1, 1), D(2026, 12, 31)),
                     *((D(y, 1, 1), D(y, 12, 31)) for y in range(2016, 2027))):
            r = teste(cfg, a, b)
            print(f"{a} a {b}: 100 € -> {r['final'] * 100:.0f} € | pior queda {r['queda']:.0%} | "
                  f"{r['ordens']} ordens | paragem: {r['parou'] or 'não'}")
        return
    if cmd not in ("correr", "retomar"):
        sys.exit(__doc__)
    agora = dt.datetime.now(UTC)
    velas, ask, bid = obter_dados(agora)
    e = json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else novo_estado(cfg, agora.date(), ask)
    if cmd == "retomar":
        e["parado"], e["pico"] = False, e["eur"] + e["btc"] * bid
    ordem = passo(e, [p for _, p in velas], ask, bid, agora.date(), cfg)
    gravar(ESTADO, json.dumps(e, indent=2))
    texto = auditor(e, velas, ask, bid, ordem, agora, cfg)
    gravar(RELATORIO, texto)
    _, media = analista([p for _, p in velas], False, cfg)
    gravar(PRINCIPAL, json.dumps({
        "t": int(agora.timestamp()), "parado": e["parado"], "dentro": e["btc"] > 0, "capital": cfg["capital_simulado_eur"],
        "valor": e["eur"] + e["btc"] * bid, "referencia": e["ref_eur"] + e["ref_btc"] * bid,
        "compra_acima": media * (1 + cfg["banda"]), "vende_abaixo": media * (1 - cfg["banda"]), "ordens": e["ordens"][-10:]}))
    import agentes  # aqui para evitar importação circular
    agentes.atualizar()  # guarda as horas que faltam, para os agentes não ficarem com buracos
    if sys.stdout:
        print(texto)


def avisar_falha(erro):
    antigo = RELATORIO.read_text(encoding="utf-8") if RELATORIO.exists() else ""
    if antigo.startswith("> **FALHOU"):
        antigo = antigo.split("\n\n", 1)[1]
    quando = f"{dt.datetime.now(UTC):%Y-%m-%d %H:%M} UTC"
    gravar(RELATORIO, f"> **FALHOU em {quando}:** {' '.join(str(erro).split())}. O que está abaixo é antigo.\n\n" + antigo)


if __name__ == "__main__":
    try:
        main()
    except Exception as erro:
        avisar_falha(erro)
        raise
