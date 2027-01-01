"""Abre a página dos agentes em http://127.0.0.1:8765 (só neste PC). Fechar a janela desliga a página."""
import json, sys, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import agentes, sistema

PORTA = 8765
URL = f"http://127.0.0.1:{PORTA}"


class Pedido(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            return self.responder(200, "text/html", (sistema.BASE / "pagina.html").read_bytes())
        if self.path.split("?")[0] != "/api":
            return self.responder(404, "text/plain", b"")
        try:
            self.responder(200, "application/json", json.dumps(agentes.obter_painel()).encode())
        except Exception as erro:
            print("Falha ao obter preços:", erro, file=sys.stderr)
            self.responder(502, "application/json", json.dumps({"erro": str(erro)}).encode())

    def responder(self, codigo, tipo, corpo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_):
        pass


class Servidor(ThreadingHTTPServer):
    allow_reuse_address = False  # no Windows, True deixava abrir dois servidores na mesma porta


if __name__ == "__main__":
    abrir = "--sem-browser" not in sys.argv
    try:
        srv = Servidor(("127.0.0.1", PORTA), Pedido)
    except OSError:
        print("A página já está aberta noutra janela:", URL)
        if abrir:
            webbrowser.open(URL)
        sys.exit()
    print(f"Página dos agentes: {URL}\nDeixa esta janela aberta enquanto a usas.", flush=True)
    if abrir:
        webbrowser.open(URL)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
