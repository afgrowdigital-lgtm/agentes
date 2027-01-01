"""Corre no GitHub de hora a hora: atualiza tudo e deixa a página pronta em site/."""
import datetime as dt, json, shutil

import agentes, sistema as s

hoje = dt.datetime.now(s.UTC).date()
feito = s.PRINCIPAL.exists() and dt.datetime.fromtimestamp(json.loads(s.PRINCIPAL.read_text())["t"], s.UTC).date() == hoje
if not feito:            # o sistema principal decide uma vez por dia, como no teste histórico
    s.main()

site = s.BASE / "site"
site.mkdir(exist_ok=True)
(site / "api").write_text(json.dumps(agentes.obter_painel()), encoding="utf-8")
shutil.copy(s.BASE / "pagina.html", site / "index.html")
print("Página pronta.", "" if feito else "Sistema principal verificado.")
