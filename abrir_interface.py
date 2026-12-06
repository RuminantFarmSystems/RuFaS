#!/usr/bin/env python3
"""Aplicação local. Use --lan para acessar pelo celular na mesma rede Wi-Fi."""
import argparse
import csv
import hashlib
import io
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from helpful_scripts.interface_rufas.rufas_data import catalog, holstein_profile
from helpful_scripts.interface_rufas.solver_dinamico import (
    carregar_dataframe_alimentos, otimizar_dieta, gerar_curva_otimizacao_leite,
)

from helpful_scripts.interface_rufas.jobs_nasem import submit, snapshot, cancel

ROOT = Path(__file__).resolve().parent
ALLOWED = {"peso_vivo", "leite_kg", "gordura_pct", "proteina_pct", "del_dias",
           "precos_custom", "alimentos_bloqueados", "teto_caroco", "preco_leite_kg"}


def calcular(body):
    if not isinstance(body, dict) or set(body) - (ALLOWED | {"curva"}):
        raise ValueError("Parâmetros desconhecidos.")
    args = {k: v for k, v in body.items() if k in ALLOWED}
    args["precos_custom"] = {int(k): float(v) for k,v in args.get("precos_custom", {}).items()}
    result = otimizar_dieta(**args)
    if body.get("curva"):
        result["curva"] = gerar_curva_otimizacao_leite(**args)
    files = ["input/data/feed/NRC_comp.csv", "helpful_scripts/nrc2001_dieta_lp/alimentos_precos.csv"]
    result["proveniencia"] = {f: hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files}
    result["cenario"] = args
    return result


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT/"interface"), **kwargs)

    def end_headers(self):
        # Local research UI changes frequently; never reuse an older screen.
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, code, data):
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if "If-Modified-Since" in self.headers:
            del self.headers["If-Modified-Since"]
        route=urlsplit(self.path)
        if route.path == '/api/rufas/perfil':
            self.send_json(200, holstein_profile()); return
        if route.path == '/api/rufas/alimentos':
            try:
                data=catalog(parse_qs(route.query).get('padrao',['NASEM'])[0])
                data['alimentos']=[{k:v for k,v in r.items() if k!='composicao'} for r in data['alimentos']]
                self.send_json(200,data)
            except ValueError as exc:self.send_json(400,{'mensagem':str(exc)})
            return
        if self.path == '/api/nasem/alimentos':
            self.send_json(200,json.loads((ROOT/'helpful_scripts/interface_rufas/alimentos_nasem.json').read_text()))
            return
        if self.path.startswith(('/api/nasem/jobs/','/api/rufas/jobs/','/api/comparacao/jobs/','/api/temporal/jobs/')):
            job = snapshot(self.path.rsplit('/',1)[-1])
            self.send_json(200 if job else 404, job or {'mensagem':'Cálculo não encontrado.'})
            return
        if self.path == "/api/alimentos":
            f,q,p = carregar_dataframe_alimentos()
            self.send_json(200, {"alimentos": f.to_dict("records"), "premix": {"kg_ms": q, "preco": p}})
        elif self.path == "/api/status":
            self.send_json(200, {"status": "online", "modo": "local", "motor": "RuFaS nativo + SciPy/SLSQP", "padroes": ["NASEM"], "comparacao": "RuFaS nativo vs PuLP/CBC", "raca": "HO", "modelo": "comparacao-nasem-nativo-vs-pulp-v1"})
        else:
            super().do_GET()

    def do_POST(self):
        # Match the actual browser address, including a Wi-Fi IP in LAN mode.
        # Never enable wildcard cross-origin writes for remote pages.
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            self.send_json(403, {"sucesso": False, "mensagem": "Origem não autorizada."})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 100000:
                raise ValueError("Tamanho de solicitação inválido.")
            body = json.loads(self.rfile.read(size))
            if self.path.startswith(('/api/nasem/jobs/','/api/rufas/jobs/','/api/comparacao/jobs/','/api/temporal/jobs/')) and self.path.endswith('/cancel'):
                job=cancel(self.path.split('/')[-2])
                self.send_json(200 if job else 404,job or {'mensagem':'Cálculo não encontrado.'})
                return
            if self.path == '/api/temporal/jobs':
                from helpful_scripts.interface_rufas.simulacao_temporal import parameters
                parameters(body)
                key=submit(body,modo='temporal')
                self.send_json(202,{'job_id':key})
                return
            if self.path == '/api/comparacao/jobs':
                key=submit(body,modo='comparacao')
                self.send_json(202,{'job_id':key})
                return
            if self.path in ('/api/nasem/jobs','/api/rufas/jobs'):
                key=submit(body)
                self.send_json(202, {'job_id':key})
                return
            if self.path not in ("/api/otimizar", "/api/exportar"):
                self.send_json(404, {"sucesso": False, "mensagem": "Rota inexistente."})
                return
            result = calcular(body)
            if self.path == "/api/exportar" and result["sucesso"]:
                # Export only the validated independent scenario, never overwrite RuFaS inputs.
                folder = ROOT/"output"/"estudo_dieta"
                folder.mkdir(parents=True, exist_ok=True)
                key = hashlib.sha256(json.dumps(result["cenario"], sort_keys=True).encode()).hexdigest()[:12]
                target = folder/f"cenario_{key}.json"
                target.write_text(json.dumps(result, ensure_ascii=False, indent=2))
                result["arquivo"] = str(target)
            self.send_json(200, result)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            self.send_json(400, {"sucesso": False, "mensagem": str(exc)})
        except Exception:
            self.send_json(500, {"sucesso": False, "mensagem": "Falha interna. Consulte o terminal."})
            import traceback
            traceback.print_exc()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    binding = parser.add_mutually_exclusive_group()
    binding.add_argument("--lan", action="store_true", help="Permitir acesso pela rede Wi-Fi do notebook.")
    binding.add_argument("--host", default="127.0.0.1", help="Endereço IPv4 de escuta (padrão: somente este notebook).")
    args = parser.parse_args()
    host = "0.0.0.0" if args.lan else args.host
    server = ThreadingHTTPServer((host, args.port), Handler)
    print(f"Estudo de dietas: http://127.0.0.1:{args.port} — Ctrl+C para encerrar", flush=True)
    if host != "127.0.0.1":
        print(f"No celular conectado à mesma rede Wi-Fi, abra http://IP_DO_NOTEBOOK:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        # Stop this application's workers when the local server is closed.
        from helpful_scripts.interface_rufas.jobs_nasem import JOBS, LOCK
        with LOCK: active=[key for key,job in JOBS.items() if job['estado'] in ('fila','executando')]
        for key in active: cancel(key)
        server.server_close()


if __name__ == "__main__":
    main()
