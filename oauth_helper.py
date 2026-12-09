#!/usr/bin/env python3
"""Gera token.json via OAuth2 (authorization code) para o app criado em Integracoes > Area Dev.

O painel so aceita URL de redirecionamento https, entao o fluxo e manual:
  1) o script abre o endereco de autorizacao no navegador;
  2) voce autoriza; o navegador vai para <ambiente>.melhorenvio.com.br/callback?code=...&state=... (pagina 404, e normal);
  3) copie o endereco COMPLETO da barra do navegador e cole aqui.

Uso (PowerShell):
  $env:MELHORENVIO_ENV="sandbox"          # ou production
  $env:MELHORENVIO_USER_AGENT="Meu App MCP (seu@email.com)"
  $env:MELHORENVIO_CLIENT_ID="<id do app>"
  python oauth_helper.py             # pede o Client Secret sem mostrar na tela
"""
import getpass, json, os, secrets, sys, time, urllib.parse, urllib.request, webbrowser
from pathlib import Path

ENV = os.environ.get("MELHORENVIO_ENV", "production").lower()
BASE = "https://sandbox.melhorenvio.com.br" if ENV == "sandbox" else "https://melhorenvio.com.br"
CID = os.environ.get("MELHORENVIO_CLIENT_ID") or input("Client ID: ").strip()
SEC = os.environ.get("MELHORENVIO_CLIENT_SECRET") or getpass.getpass("Client Secret (nao aparece): ").strip()
UA = os.environ.get("MELHORENVIO_USER_AGENT") or sys.exit("Defina MELHORENVIO_USER_AGENT")
REDIRECT = os.environ.get("MELHORENVIO_REDIRECT", BASE + "/callback")
SCOPES = ("cart-read cart-write companies-read orders-read products-read shipping-calculate shipping-cancel "
          "shipping-checkout shipping-companies shipping-generate shipping-preview shipping-print "
          "shipping-share shipping-tracking ecommerce-shipping transactions-read users-read purchases-read")
state = secrets.token_urlsafe(12)
url = f"{BASE}/oauth/authorize?" + urllib.parse.urlencode({
    "client_id": CID, "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPES, "state": state})
print("Autorize neste endereco (abrindo no navegador):\n", url)
webbrowser.open(url)
back = input("\nCole aqui o endereco completo para onde o navegador foi redirecionado:\n> ").strip()
q = urllib.parse.parse_qs(urllib.parse.urlparse(back).query)
if q.get("state", [""])[0] != state or "code" not in q:
    sys.exit("Endereco sem 'code' valido ou 'state' diferente. Nada gravado.")
body = json.dumps({"grant_type": "authorization_code", "client_id": CID, "client_secret": SEC,
                   "redirect_uri": REDIRECT, "code": q["code"][0]}).encode()
req = urllib.request.Request(BASE + "/oauth/token", data=body, method="POST",
      headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA})
tok = json.loads(urllib.request.urlopen(req, timeout=30).read())
tok["obtained_at"] = int(time.time()); tok["env"] = ENV
Path(__file__).with_name("token.json").write_text(json.dumps(tok, indent=2), encoding="utf-8")
print("token.json gravado em", Path(__file__).with_name("token.json"))
