"""Vários agentes SIMULADOS a negociar BTC/EUR ao mesmo tempo, cada um com a sua regra.

Não guarda a carteira: guarda só os preços de hora a hora e volta a calcular tudo a partir deles.
Assim as horas em que o PC esteve desligado são recuperadas (a Kraken dá os últimos 30 dias).
Mudar uma regra reescreve os resultados passados desse agente.
"""
import json, threading, time

import sistema as s

HORAS = s.BASE / "dados" / "btc_eur_horas.json"
H = 3600
CAPITAL = 200.0
COMISSAO = 0.008     # Kraken Pro, taker, primeiro escalão
DERRAPAGEM = 0.0005
AQUECIMENTO = 72     # horas de preços de que a regra mais longa precisa


def eur(x):
    return f"{x:,.0f} €".replace(",", "\u00a0").replace(" €", "\u00a0€")


# Cada regra recebe os fechos até à hora atual e a posição aberta ({"preco","t"} ou None).
# Devolve (quer estar dentro?, porquê, o que falta para agir).
def alvo(c, pos, t, saiu):
    if pos:
        cima, baixo = pos["preco"] * 1.04, pos["preco"] * 0.97
        if c[-1] >= cima:
            return False, f"Chegou ao alvo de +4% ({eur(cima)}).", ""
        if c[-1] <= baixo:
            return False, f"Caiu 3% desde a compra ({eur(baixo)}): corta a perda.", ""
        return True, "", f"Vende se fechar acima de {eur(cima)} ou abaixo de {eur(baixo)}"
    if saiu and t - saiu < 24 * H:
        return False, "", "Volta a comprar 24 horas depois da última venda"
    return True, "Está fora, por isso compra já e define logo o preço de saída.", ""


def rsi(c, n=14):
    d = [b - a for a, b in zip(c[-n - 1:], c[-n:])]
    sobe, desce = sum(x for x in d if x > 0), -sum(x for x in d if x < 0)
    return 100 * sobe / (sobe + desce) if sobe + desce else 50.0


def recuos(c, pos, t, saiu):
    r = rsi(c)
    if pos:
        baixo = pos["preco"] * 0.95
        if r > 60:
            return False, f"O preço recuperou (RSI {r:.0f}, acima de 60).", ""
        if c[-1] <= baixo:
            return False, f"Caiu 5% desde a compra ({eur(baixo)}): corta a perda.", ""
        return True, "", f"Vende com RSI acima de 60 (agora {r:.0f}) ou abaixo de {eur(baixo)}"
    if r < 25:
        return True, f"Caiu depressa demais (RSI {r:.0f}, abaixo de 25): aposta numa recuperação.", ""
    return False, "", f"Compra com RSI abaixo de 25 (agora {r:.0f})"


def rutura(c, pos, t, saiu):
    topo, fundo = max(c[-49:-1]), min(c[-25:-1])
    if pos:
        if c[-1] < fundo:
            return False, f"Fechou abaixo do mínimo de 24 horas ({eur(fundo)}): a subida perdeu força.", ""
        return True, "", f"Vende se fechar abaixo de {eur(fundo)}"
    if c[-1] > topo:
        return True, f"Fechou acima do máximo de 48 horas ({eur(topo)}): segue a subida.", ""
    return False, "", f"Compra se fechar acima de {eur(topo)}"


def medias(c, pos, t, saiu):
    rapida, lenta = sum(c[-12:]) / 12, sum(c[-48:]) / 48
    if rapida > lenta:
        return True, f"A média de 12 horas ({eur(rapida)}) passou acima da de 48 horas ({eur(lenta)}).", "Vende quando a média de 12 horas ficar abaixo da de 48"
    return False, f"A média de 12 horas ({eur(rapida)}) desceu abaixo da de 48 horas ({eur(lenta)}).", "Compra quando a média de 12 horas ficar acima da de 48"


def manter(c, pos, t, saiu):
    return True, "Compra uma vez e nunca vende. Serve de comparação para os outros.", "Nunca vende"


AGENTES = [
    ("alvo", "Alvo fixo", "Compra logo e decide à partida onde sai: ganha 4% ou perde 3%.", alvo),
    ("recuos", "Recuos", "Compra depois de uma queda rápida e vende quando o preço recupera.", recuos),
    ("rutura", "Rutura", "Compra quando o preço passa o máximo de 2 dias. Vende no mínimo de 1 dia.", rutura),
    ("medias", "Médias", "Compra quando o preço recente está acima da média de 2 dias.", medias),
    ("manter", "Comprar e não mexer", "Compra uma vez e fica. Se um agente não ganhar a este, não valeu o trabalho.", manter),
]


def simular(regra, velas, abertura, inicio):
    """Decide no fecho de cada hora e executa na abertura da hora seguinte. `abertura` é a da hora em curso."""
    fechos = [v[2] for v in velas]
    dinheiro, btc, pos, saiu = CAPITAL, 0.0, None, None
    ordens, curva, pico, queda, comissoes, falta = [], [], CAPITAL, 0.0, 0.0, ""
    for i in range(AQUECIMENTO, len(velas)):
        t = velas[i][0] + H                       # momento em que a vela fecha
        if t < inicio:
            continue
        preco = velas[i + 1][1] if i + 1 < len(velas) else abertura
        quer, porque, falta = regra(fechos[i - AQUECIMENTO:i + 1], pos, t, saiu)
        if quer and not pos:
            p = preco * (1 + DERRAPAGEM)
            com = dinheiro * COMISSAO
            btc = (dinheiro - com) / p
            ordens.append({"t": t, "tipo": "compra", "preco": p, "eur": dinheiro, "comissao": com, "porque": porque})
            pos = {"preco": p, "t": t, "custo": dinheiro}
            comissoes += com
            dinheiro = 0.0
            falta = regra(fechos[i - AQUECIMENTO:i + 1], pos, t, saiu)[2]
        elif pos and not quer:
            p = preco * (1 - DERRAPAGEM)
            bruto = btc * p
            com = bruto * COMISSAO
            dinheiro, btc = bruto - com, 0.0
            comissoes += com
            ordens.append({"t": t, "tipo": "venda", "preco": p, "eur": dinheiro, "comissao": com, "porque": porque,
                           "resultado": dinheiro - pos["custo"], "pct": dinheiro / pos["custo"] - 1,
                           "horas": (t - pos["t"]) // H})
            pos, saiu = None, t
            falta = regra(fechos[i - AQUECIMENTO:i + 1], pos, t, saiu)[2]
        valor = dinheiro + btc * preco
        pico = max(pico, valor)
        queda = min(queda, valor / pico - 1)
        curva.append([t, round(valor, 4)])
    return {"dinheiro": dinheiro, "btc": btc, "pos": pos, "ordens": ordens, "curva": curva,
            "queda": queda, "comissoes": comissoes, "falta": falta}


def estatisticas(r, agora):
    """`agora` é o último preço. O valor conta a posição aberta a esse preço, sem a comissão de saída."""
    fechadas = [o["resultado"] for o in r["ordens"] if o["tipo"] == "venda"]
    ganhos, perdas = [x for x in fechadas if x > 0], [x for x in fechadas if x <= 0]
    valor = r["dinheiro"] + r["btc"] * agora
    return {"valor": valor, "total": valor - CAPITAL, "pct": valor / CAPITAL - 1,
            "realizado": sum(fechadas), "aberto": r["btc"] * agora - r["pos"]["custo"] if r["pos"] else 0.0,
            "fechadas": len(fechadas), "ganhas": len(ganhos), "perdidas": len(perdas),
            "lucros": sum(ganhos), "prejuizos": sum(perdas),
            "melhor": max(fechadas, default=None), "pior": min(fechadas, default=None),
            "comissoes": r["comissoes"], "queda": min(r["queda"], valor / max([CAPITAL] + [v for _, v in r["curva"]]) - 1)}


# --- Preços
_trinco = threading.Lock()
_cache = {"quando": 0.0, "dados": None}


def atualizar():
    """Junta as velas novas ao ficheiro. Devolve (ficheiro, abertura da hora em curso, último preço)."""
    velas = [[int(v[0]), float(v[1]), float(v[4])] for v in s.kraken("OHLC?pair=XBTEUR&interval=60")["XXBTZEUR"]]
    fechadas, atual = velas[:-1], velas[-1]       # a última ainda está a decorrer
    if any(p <= 0 for v in velas for p in v[1:]) or time.time() - atual[0] > 2 * H:
        raise ValueError("preços da Kraken inválidos ou desatualizados")
    d = json.loads(HORAS.read_text(encoding="utf-8")) if HORAS.exists() else {"inicio": atual[0], "velas": []}
    todas = {v[0]: v for v in d["velas"]}
    for v in fechadas:
        todas.setdefault(v[0], v)                 # uma vela fechada nunca é reescrita
    d["velas"] = [todas[k] for k in sorted(todas)]
    s.gravar(HORAS, json.dumps(d))
    return d, atual[1], atual[2]


def painel(d, abertura, ultimo):
    velas = d["velas"]
    ensaio = velas[AQUECIMENTO][0] + H
    vistas = {}
    for nome, inicio in (("vivo", d["inicio"]), ("ensaio", max(ensaio, velas[-1][0] - 27 * 24 * H))):
        ags = []
        for id_, titulo, regra_txt, regra in AGENTES:
            r = simular(regra, velas, abertura, inicio)
            ags.append({"id": id_, "nome": titulo, "regra": regra_txt, "dentro": bool(r["pos"]), "btc": r["btc"], "falta": r["falta"],
                        "preco_compra": r["pos"]["preco"] if r["pos"] else None,
                        "ordens": r["ordens"], "curva": r["curva"], "stats": estatisticas(r, ultimo)})
        vistas[nome] = {"inicio": inicio, "agentes": ags,
                        "precos": [[v[0] + H, v[2]] for v in velas if v[0] + H >= inicio - (48 * H if nome == "vivo" else H)]}
    principal = json.loads(s.PRINCIPAL.read_text(encoding="utf-8")) if s.PRINCIPAL.exists() else None
    return {"principal": principal, "agora": int(time.time()), "preco": ultimo, "capital": CAPITAL, "vistas": vistas,
            "falhas": sum(b[0] - a[0] != H for a, b in zip(velas, velas[1:]) if b[0] >= d["inicio"])}


def obter_painel():
    with _trinco:
        if not _cache["dados"] or time.time() - _cache["quando"] > 55:
            _cache["dados"] = painel(*atualizar())
            _cache["quando"] = time.time()
        return _cache["dados"]
