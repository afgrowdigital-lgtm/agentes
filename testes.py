import datetime as dt, unittest
import sistema as s
import agentes as a
C = dict(capital_simulado_eur=200, media_dias=200, banda=.05, exposicao_maxima=.5, paragem_queda=.25, comissao=.008, derrapagem_teste=.0005)
D = dt.date(2027, 1, 4)
def velas(n=300): return [(D - dt.timedelta(days=n - i), 100.0) for i in range(n)]

class T(unittest.TestCase):
    def test_sinal_e_banda(self):
        self.assertTrue(s.analista([100] * 199 + [120], False, C)[0])
        self.assertFalse(s.analista([100] * 199 + [80], True, C)[0])
        for d in (True, False): self.assertEqual(s.analista([100] * 199 + [102], d, C)[0], d)
    def test_compra_metade_e_paga_comissoes(self):
        e = s.novo_estado(C, D, 100)
        s.executor(e, True, 100, 100, D, C); self.assertAlmostEqual(e["eur"], 100); self.assertAlmostEqual(e["btc"], .992)
        s.executor(e, False, 100, 100, D, C); self.assertAlmostEqual(e["eur"], 198.4064); self.assertEqual(e["btc"], 0)
    def test_risco_vende_e_bloqueia(self):
        e = s.novo_estado(C, D, 100); sobe = [100] * 199 + [120]
        self.assertEqual(s.passo(e, sobe, 100, 100, D, C)["tipo"], "COMPRA")
        self.assertEqual(s.passo(e, sobe, 40, 40, D, C)["tipo"], "VENDA")   # mesma semana: o risco não espera
        self.assertTrue(e["parado"])
        self.assertIsNone(s.passo(e, sobe, 100, 100, D + dt.timedelta(days=7), C))
    def test_um_sinal_por_semana(self):
        e = s.novo_estado(C, D, 100)
        s.passo(e, [100] * 200, 100, 100, D, C)
        self.assertIsNone(s.passo(e, [100] * 199 + [120], 100, 100, D + dt.timedelta(days=1), C))
        self.assertIsNotNone(s.passo(e, [100] * 199 + [120], 100, 100, D + dt.timedelta(days=7), C))
    def test_dados_maus_sao_recusados(self):
        s.validar(velas(), D)
        mau = velas(); mau[50] = (mau[50][0], 1.0)
        for v, h in ((velas()[:50] + velas()[51:], D), (mau, D), (velas(), D + dt.timedelta(days=3)), (velas(100), D)):
            with self.assertRaises(ValueError): s.validar(v, h)
    def test_falha_aparece_uma_vez_no_relatorio(self):
        import tempfile, pathlib
        antes = s.RELATORIO
        with tempfile.TemporaryDirectory() as d:
            s.RELATORIO = pathlib.Path(d) / "r.md"
            try:
                s.RELATORIO.write_text("# Relatório\n\ncorpo\n", encoding="utf-8")
                s.avisar_falha("sem rede"); s.avisar_falha("sem rede")
                t = s.RELATORIO.read_text(encoding="utf-8")
            finally: s.RELATORIO = antes
        self.assertEqual(t.count("FALHOU"), 1); self.assertTrue(t.endswith("# Relatório\n\ncorpo\n"))

def horas(precos):  # [início, abertura, fecho]; a abertura é o fecho anterior
    return [[i * a.H, precos[max(i - 1, 0)], float(p)] for i, p in enumerate(precos)]
def corre(regra, precos, inicio=None):
    return a.simular(regra, horas(precos), float(precos[-1]), a.AQUECIMENTO * a.H if inicio is None else inicio)

class Agentes(unittest.TestCase):
    def test_alvo_ganha_e_contas_batem(self):
        r = corre(a.alvo, [100] * 75 + [105] * 5)
        self.assertEqual([o["tipo"] for o in r["ordens"]], ["compra", "venda"])
        esperado = 200 * .992 / 100.05 * 105 * .9995 * .992
        self.assertAlmostEqual(r["ordens"][1]["eur"], esperado)
        e = a.estatisticas(r, 105)
        self.assertAlmostEqual(e["total"], esperado - 200); self.assertAlmostEqual(e["total"], e["realizado"] + e["aberto"])
        self.assertEqual((e["ganhas"], e["perdidas"]), (1, 0))
    def test_alvo_corta_perda_e_espera_24h(self):
        r = corre(a.alvo, [100] * 75 + [96] * 40)
        c, v, c2 = r["ordens"]
        self.assertLess(v["resultado"], 0); self.assertEqual(c2["t"] - v["t"], 24 * a.H)
    def test_cada_regra_compra_e_vende(self):
        onda = [100 + (i % 60 if i % 120 < 60 else 60 - i % 60) * .5 for i in range(600)]
        for _, n, _, f in a.AGENTES[:-1]:
            tipos = [o["tipo"] for o in corre(f, onda)["ordens"]]
            self.assertIn("venda", tipos, n); self.assertEqual(tipos, (["compra", "venda"] * 300)[:len(tipos)], n)
        self.assertEqual(len(corre(a.manter, onda)["ordens"]), 1)
    def test_nao_espreita_o_futuro(self):
        import random; random.seed(1)
        p = [100.0]
        for _ in range(500): p.append(p[-1] * (1 + random.gauss(0, .01)))
        for _, n, _, f in a.AGENTES:
            curto = a.simular(f, horas(p)[:300], horas(p)[300][1], a.AQUECIMENTO * a.H)["ordens"]
            todo = [o for o in corre(f, p)["ordens"] if o["t"] <= 300 * a.H]
            self.assertEqual(curto, todo, n)
    def test_valor_conta_posicao_aberta(self):
        r = corre(a.manter, [100] * 80); e = a.estatisticas(r, 110)
        self.assertAlmostEqual(e["valor"], 200 * .992 / 100.05 * 110); self.assertAlmostEqual(e["aberto"], e["total"]); self.assertEqual(e["fechadas"], 0)

if __name__ == "__main__": unittest.main()
