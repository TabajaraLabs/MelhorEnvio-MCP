#!/usr/bin/env python3
"""Servidor MCP para o Melhor Envio (API v2). Versao: ver variavel VERSAO abaixo.

Variaveis de ambiente:
  MELHORENVIO_TOKEN       token de acesso (Bearer). Alternativa: token.json gerado por oauth_helper.
  MELHORENVIO_ENV         "production" (padrao) ou "sandbox"
  MELHORENVIO_USER_AGENT  OBRIGATORIO pela API: "NomeDoApp (seu@email.com)"
  MELHORENVIO_CLIENT_ID / MELHORENVIO_CLIENT_SECRET  (opcional, p/ renovar token automaticamente)

Seguranca: comprar etiquetas gasta saldo da carteira. A tool me_comprar_etiquetas
so executa se `total_confirmado` bater com a soma do carrinho.
"""
import json, os, sys, time, urllib.request, urllib.error, urllib.parse
from pathlib import Path
from mcp.server.fastmcp import FastMCP

VERSAO = "1.04"  # historico: 1.04 me_etiqueta_avulsa (valida CPF/CEP, cota e cria 1 etiqueta no carrinho);  1.01 base; 1.02 planilha le coluna Envio (P/S), remetente automatico, padroes de pacote/produto; 1.03 campo agency no carrinho (corrige HTTP 500 no sandbox); publico: padroes genericos
HERE = Path(__file__).resolve().parent
TOKEN_FILE = HERE / "token.json"
ENV = os.environ.get("MELHORENVIO_ENV", "production").lower()
BASE = "https://sandbox.melhorenvio.com.br" if ENV == "sandbox" else "https://melhorenvio.com.br"
UA = os.environ.get("MELHORENVIO_USER_AGENT", "")
# Agencia/unidade de postagem enviada no carrinho. O sandbox devolve HTTP 500 se o campo `agency` faltar; use 1 la.
# Em producao, deixe vazio ou informe o id de uma agencia (GET me/shipment/agencies).
AGENCIA = os.environ.get("MELHORENVIO_AGENCY") or ("1" if ENV == "sandbox" else "")

mcp = FastMCP("melhor-envio")


# ---------------------------------------------------------------- HTTP / auth
def _load_tokens():
    if TOKEN_FILE.exists():
        return json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    t = os.environ.get("MELHORENVIO_TOKEN")
    return {"access_token": t} if t else {}


def _refresh(tokens):
    cid, sec = os.environ.get("MELHORENVIO_CLIENT_ID"), os.environ.get("MELHORENVIO_CLIENT_SECRET")
    if not (tokens.get("refresh_token") and cid and sec):
        return None
    body = json.dumps({"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                       "client_id": cid, "client_secret": sec}).encode()
    req = urllib.request.Request(BASE + "/oauth/token", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        new = json.loads(r.read())
    new["obtained_at"] = int(time.time())
    TOKEN_FILE.write_text(json.dumps(new, indent=2), encoding="utf-8")
    return new


def api(method, path, body=None, query=None, _retry=True):
    if not UA:
        raise RuntimeError("Defina MELHORENVIO_USER_AGENT, ex.: 'MeuApp (meu@email.com)' (a API exige).")
    tokens = _load_tokens()
    if not tokens.get("access_token"):
        raise RuntimeError("Sem token. Defina MELHORENVIO_TOKEN ou rode oauth_helper para gerar token.json.")
    url = BASE + "/api/v2/" + path.lstrip("/")
    if query:
        url += "?" + urllib.parse.urlencode(query, doseq=True)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + tokens["access_token"], "Accept": "application/json",
        "Content-Type": "application/json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {"ok": True}
    except urllib.error.HTTPError as e:
        if e.code == 401 and _retry and _refresh(tokens):
            return api(method, path, body, query, _retry=False)
        detail = e.read().decode("utf-8", "replace")[:2000]
        raise RuntimeError(f"Melhor Envio HTTP {e.code}: {detail}")


def _items(resp):
    return resp.get("data", []) if isinstance(resp, dict) else resp


# ---------------------------------------------------------------- consulta
@mcp.tool()
def me_versao() -> dict:
    """Versao do servidor MCP e ambiente em uso (sandbox ou production)."""
    return {"versao": VERSAO, "ambiente": ENV, "arquivo": Path(__file__).name}


@mcp.tool()
def me_usuario() -> dict:
    """Dados da conta autenticada (nome, e-mail, etc.). Bom para testar o token."""
    return api("GET", "me")


@mcp.tool()
def me_saldo() -> dict:
    """Saldo da carteira do Melhor Envio (comprar etiquetas debita daqui)."""
    return api("GET", "me/balance")


@mcp.tool()
def me_enderecos_remetente() -> dict:
    """Enderecos cadastrados na conta (usados como remetente 'from')."""
    return api("GET", "me/addresses")


@mcp.tool()
def me_servicos() -> dict:
    """Lista de servicos/transportadoras disponiveis (id usado em 'service')."""
    return api("GET", "me/shipment/services")


@mcp.tool()
def me_calcular_frete(cep_origem: str, cep_destino: str, peso_kg: float, altura_cm: float,
                      largura_cm: float, comprimento_cm: float, valor_declarado: float = 0,
                      quantidade: int = 1) -> dict:
    """Cotacao de frete entre dois CEPs para um pacote. Retorna uma entrada por servico (id, preco, prazo)."""
    body = {"from": {"postal_code": cep_origem}, "to": {"postal_code": cep_destino},
            "products": [{"id": "1", "width": largura_cm, "height": altura_cm, "length": comprimento_cm,
                          "weight": peso_kg, "insurance_value": valor_declarado, "quantity": quantidade}]}
    return api("POST", "me/shipment/calculate", body)


# ---------------------------------------------------------------- carrinho
@mcp.tool()
def me_adicionar_ao_carrinho(item: dict) -> dict:
    """Cria UMA etiqueta no carrinho (nao paga nada). `item` segue o corpo de POST /me/cart:
    service (int), from{name,phone,email,document,address,number,district,city,state_abbr,postal_code,country_id,...},
    to{...mesmos campos}, products[{name,quantity,unitary_value}], volumes[{height,width,length,weight}],
    options{insurance_value,receipt,own_hand,reverse,non_commercial,...}."""
    if AGENCIA and "agency" not in item:
        item = {**item, "agency": int(AGENCIA)}
    return api("POST", "me/cart", item)


@mcp.tool()
def me_listar_carrinho() -> dict:
    """Etiquetas no carrinho, ainda nao pagas (id, servico, preco, remetente, destinatario)."""
    return api("GET", "me/cart")


@mcp.tool()
def me_remover_do_carrinho(order_id: str) -> dict:
    """Remove do carrinho uma etiqueta que ainda nao foi paga."""
    return api("DELETE", f"me/cart/{order_id}")


# ---------------------------------------------------------------- compra (gasta dinheiro)
@mcp.tool()
def me_comprar_etiquetas(order_ids: list[str], total_confirmado: float) -> dict:
    """PAGA etiquetas do carrinho com o saldo da carteira. GASTA DINHEIRO e nao e reversivel como compra.
    So chame depois de mostrar ao usuario a lista e o total e receber um 'sim' explicito.
    `total_confirmado` deve ser igual a soma dos precos dessas etiquetas no carrinho (conferido aqui)."""
    cart = {str(i["id"]): i for i in _items(api("GET", "me/cart"))}
    missing = [o for o in order_ids if str(o) not in cart]
    if missing:
        raise RuntimeError(f"IDs fora do carrinho: {missing}")
    total = round(sum(float(cart[str(o)].get("price") or 0) for o in order_ids), 2)
    if abs(total - round(total_confirmado, 2)) > 0.005:
        raise RuntimeError(f"Total do carrinho para esses IDs e R$ {total:.2f}, diferente do confirmado "
                           f"(R$ {total_confirmado:.2f}). Nada foi comprado.")
    return api("POST", "me/shipment/checkout", {"orders": order_ids})


@mcp.tool()
def me_gerar_etiquetas(order_ids: list[str]) -> dict:
    """Gera as etiquetas ja pagas (obrigatorio antes de imprimir)."""
    return api("POST", "me/shipment/generate", {"orders": order_ids})


@mcp.tool()
def me_imprimir_etiquetas(order_ids: list[str], modo: str = "private") -> dict:
    """Devolve o link (url) do PDF para imprimir etiquetas geradas. modo: 'private' (precisa estar logado) ou 'public'."""
    return api("POST", "me/shipment/print", {"mode": modo, "orders": order_ids})


@mcp.tool()
def me_cancelar_etiqueta(order_id: str, motivo: str = "Cancelamento solicitado pelo usuario", reason_id: int = 2) -> dict:
    """Cancela uma etiqueta (reembolsa o valor, conforme regras do Melhor Envio)."""
    return api("POST", "me/shipment/cancel", {"order": {"id": order_id, "reason_id": reason_id, "description": motivo}})


# ---------------------------------------------------------------- acompanhamento
@mcp.tool()
def me_buscar_etiquetas(status: str = "", busca: str = "", limite: int = 50) -> dict:
    """Lista etiquetas da conta. status: pending, released, posted, delivered, canceled, undelivered...
    busca: texto livre (protocolo, codigo de rastreio, nome, documento)."""
    q = {"per_page": limite}
    if status: q["status"] = status
    if busca: q["q"] = busca
    return api("GET", "me/orders", query=q)


@mcp.tool()
def me_detalhar_etiqueta(order_id: str) -> dict:
    """Detalhes completos de uma etiqueta."""
    return api("GET", f"me/orders/{order_id}")


@mcp.tool()
def me_rastrear(order_ids: list[str]) -> dict:
    """Rastreamento das etiquetas (status, datas de postagem/entrega)."""
    return api("POST", "me/shipment/tracking", {"orders": order_ids})


@mcp.tool()
def me_api_get(caminho: str, parametros: dict | None = None) -> dict:
    """GET generico (somente leitura) em /api/v2/<caminho>, para endpoints sem tool propria."""
    return api("GET", caminho, query=parametros)


# ---------------------------------------------------------------- planilha -> carrinho
COLS = {"nome": "name", "telefone": "phone", "email": "email", "cpf": "document", "cep": "postal_code",
        "rua": "address", "numero": "number", "complemento": "complement", "bairro": "district",
        "cidade": "city", "uf": "state_abbr"}
SERVICO_POR_LETRA = {"P": 1, "S": 2}  # P = PAC, S = SEDEX
PACOTE_PADRAO = {"height": 3, "width": 11, "length": 16, "weight": 0.5}


def _norm(h):
    h = str(h or "").strip().lower()
    for a, b in (("\u00fa", "u"), ("\u00e9", "e"), ("\u00e7", "c"), ("\u00e3", "a"), ("\u00ba", "o")):
        h = h.replace(a, b)
    return h


def _digitos(v):
    return "".join(ch for ch in str(v) if ch.isdigit())


def _remetente():
    """Monta o 'from' com os dados da conta (me/) e o primeiro endereco cadastrado (me/addresses)."""
    u = api("GET", "me")
    ends = _items(api("GET", "me/addresses"))
    if not ends:
        raise RuntimeError("Conta sem endereco de remetente cadastrado.")
    e = ends[0]
    ph = u.get("phone")
    if isinstance(ph, dict):
        ph = ph.get("phone")
    nome = (str(u.get("firstname", "")) + " " + str(u.get("lastname", ""))).strip()
    rem = {"name": nome, "phone": _digitos(ph or ""), "email": u.get("email"),
           "document": _digitos(u.get("document") or ""), "address": e.get("address"),
           "complement": e.get("complement") or "", "number": e.get("number"),
           "district": e.get("district"), "city": (e.get("city") or {}).get("city"),
           "state_abbr": ((e.get("city") or {}).get("state") or {}).get("state_abbr"),
           "postal_code": _digitos(e.get("postal_code")), "country_id": "BR"}
    faltam = [k for k in ("name", "phone", "email", "document", "address", "number", "district", "city",
                          "state_abbr", "postal_code") if not rem.get(k)]
    return rem, faltam


@mcp.tool()
def me_planilha_para_carrinho(arquivo_xlsx: str, simular: bool = True, linhas: list[str] | None = None,
                              pacote: dict | None = None, descricao_produto: str = "Produto",
                              valor_declarado: float = 1.0, nao_comercial: bool = True,
                              remetente: dict | None = None) -> dict:
    """Le uma planilha .xlsx (1a aba) e cria uma etiqueta NO CARRINHO por linha, sem pagar.
    Colunas lidas pelo cabecalho: 'Ref' (opcional; rotulo da linha, senao usa o numero da linha), 'Envio (P/S)' (P=PAC, S=SEDEX; vazio = ignora a linha),
    Nome, CPF, Telefone, Email, CEP, Rua, Numero, Complemento, Bairro, Cidade, UF.
    Padroes: caixa 16x11x3 cm 500 g, item 'Produto' a R$ 1,00, envio nao comercial (declaracao de conteudo). Ajuste `pacote`, `descricao_produto` e `valor_declarado` ao seu caso.
    Remetente: se omitido, usa a conta autenticada. `linhas` (ex. ['29/30']) restringe as linhas processadas.
    Antes de incluir, cota o servico escolhido e pula a linha se a transportadora nao atende o CEP.
    Com simular=True (padrao) so valida e cota; nada e criado."""
    from openpyxl import load_workbook
    pac = {**PACOTE_PADRAO, **(pacote or {})}
    if remetente:
        rem, faltam = remetente, []
    else:
        rem, faltam = _remetente()
    if faltam:
        return {"erro": "Dados do remetente incompletos na conta", "faltam": faltam, "remetente": rem}
    ws = load_workbook(arquivo_xlsx, data_only=True).active
    heads = [_norm(c.value) for c in ws[1]]
    ok, ignoradas, erros = [], [], []
    for n, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        r = dict(zip(heads, row))
        ref = str(r.get("ref") or r.get("no (xx/30)") or n)
        letra = str(r.get("envio (p/s)") or "").strip().upper()
        if linhas and ref not in linhas:
            continue
        if not letra:
            ignoradas.append(ref)
            continue
        if letra not in SERVICO_POR_LETRA:
            erros.append({"linha": ref, "erro": f"Envio '{letra}' invalido (use P ou S)"})
            continue
        rec = {COLS[h]: str(v).strip() for h, v in r.items() if h in COLS and v not in (None, "")}
        falt = [c for c in ("name", "phone", "postal_code", "address", "number", "district", "city", "state_abbr") if c not in rec]
        if falt:
            erros.append({"linha": ref, "erro": "Campos faltando: " + ", ".join(falt)})
            continue
        rec["postal_code"] = _digitos(rec["postal_code"])
        rec["phone"] = _digitos(rec["phone"])
        if "document" in rec:
            rec["document"] = _digitos(rec["document"])
        rec["country_id"] = "BR"
        servico = SERVICO_POR_LETRA[letra]
        cot = api("POST", "me/shipment/calculate", {
            "from": {"postal_code": rem["postal_code"]}, "to": {"postal_code": rec["postal_code"]},
            "products": [{"id": "1", "width": pac["width"], "height": pac["height"], "length": pac["length"],
                          "weight": pac["weight"], "insurance_value": valor_declarado, "quantity": 1}]})
        sel = next((c for c in (cot if isinstance(cot, list) else []) if c.get("id") == servico), None)
        if not sel or sel.get("error"):
            erros.append({"linha": ref, "erro": f"{'PAC' if servico == 1 else 'SEDEX'}: " + (sel or {}).get("error", "sem cotacao")})
            continue
        item = {"service": servico, "from": rem, "to": rec,
                "products": [{"name": descricao_produto, "quantity": 1, "unitary_value": valor_declarado}],
                "volumes": [{"height": pac["height"], "width": pac["width"], "length": pac["length"], "weight": pac["weight"]}],
                "options": {"insurance_value": valor_declarado, "receipt": False, "own_hand": False,
                            "reverse": False, "non_commercial": nao_comercial}}
        if AGENCIA:
            item["agency"] = int(AGENCIA)
        ok.append({"linha": ref, "nome": rec["name"], "servico": "PAC" if servico == 1 else "SEDEX",
                   "preco": sel.get("price"), "prazo_dias": sel.get("delivery_time"), "_item": item})
    saida = {"versao": VERSAO, "ambiente": ENV, "simulado": simular, "sem_marca_envio": ignoradas, "erros": erros}
    if simular:
        saida["validas"] = [{k: v for k, v in o.items() if k != "_item"} for o in ok]
        saida["total_cotado"] = round(sum(float(o["preco"] or 0) for o in ok), 2)
        return saida
    criados = []
    for o in ok:
        try:
            resp = api("POST", "me/cart", o["_item"])
            criados.append({"linha": o["linha"], "nome": o["nome"], "servico": o["servico"], "preco": o["preco"],
                            "order_id": resp.get("id")})
        except Exception as e:
            erros.append({"linha": o["linha"], "erro": str(e)})
    saida["criados"] = criados
    return saida


# ---------------------------------------------------------------- etiqueta avulsa
def _cpf_valido(cpf):
    c = _digitos(cpf)
    if len(c) != 11 or c == c[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(c[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != int(c[n]):
            return False
    return True


def _viacep(cep):
    try:
        req = urllib.request.Request(f"https://viacep.com.br/ws/{cep}/json/", headers={"User-Agent": UA or "melhor-envio-mcp"})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))
        return None if d.get("erro") else d
    except Exception:
        return None


@mcp.tool()
def me_etiqueta_avulsa(nome: str, cpf: str, telefone: str, cep: str, numero: str,
                       altura_cm: float, largura_cm: float, comprimento_cm: float, peso_kg: float,
                       valor_seguro: float, conteudo: str, servico: str = "", rua: str = "",
                       complemento: str = "", bairro: str = "", cidade: str = "", uf: str = "",
                       email: str = "", nao_comercial: bool = True, criar_no_carrinho: bool = False) -> dict:
    """Prepara UMA etiqueta avulsa (fora da planilha). Valida o CPF, confere/completa o endereco pelo ViaCEP,
    checa os limites dos Correios, cota PAC/SEDEX/Mini Envios e, se `servico` ('P' ou 'S') for dado e
    criar_no_carrinho=True, cria a etiqueta NO CARRINHO (nao paga nada; pagar so com me_comprar_etiquetas).
    Sem `servico` ou com criar_no_carrinho=False, so devolve a validacao e a cotacao.
    Padroes: envio nao comercial com declaracao de conteudo; item = `conteudo`, 1 un., valor = `valor_seguro`."""
    avisos, erros = [], []
    if not _cpf_valido(cpf):
        erros.append("CPF invalido (digitos verificadores nao conferem)")
    cep_d = _digitos(cep)
    if len(cep_d) != 8:
        erros.append(f"CEP '{cep}' nao tem 8 digitos")
    if erros:
        return {"ok": False, "erros": erros}
    end = {"rua": rua, "bairro": bairro, "cidade": cidade, "uf": uf.upper()}
    v = _viacep(cep_d)
    if v is None:
        avisos.append("ViaCEP nao respondeu ou CEP inexistente: enderecos nao conferidos")
    else:
        ref = {"rua": v.get("logradouro", ""), "bairro": v.get("bairro", ""), "cidade": v.get("localidade", ""), "uf": v.get("uf", "")}
        for k, val in ref.items():
            if not end[k]:
                end[k] = val
            elif k in ("cidade", "uf") and _norm(end[k]) != _norm(val):
                avisos.append(f"{k} informado '{end[k]}' difere do ViaCEP '{val}'")
            elif k == "rua" and _norm(end[k]) != _norm(val):
                avisos.append(f"rua informada '{end[k]}'; ViaCEP grafa '{val}'")
    falt = [k for k, val in end.items() if not val]
    if falt:
        return {"ok": False, "erros": ["Endereco incompleto: " + ", ".join(falt)], "avisos": avisos}
    lados = sorted([altura_cm, largura_cm, comprimento_cm])
    if peso_kg > 30 or lados[-1] > 100 or sum(lados) > 200:
        avisos.append("Caixa fora dos limites de PAC/SEDEX (30 kg, lado max 100 cm, soma max 200 cm)")
    cot = api("POST", "me/shipment/calculate", {
        "from": {"postal_code": _remetente_cep()}, "to": {"postal_code": cep_d},
        "products": [{"id": "1", "width": largura_cm, "height": altura_cm, "length": comprimento_cm,
                      "weight": peso_kg, "insurance_value": valor_seguro, "quantity": 1}]})
    cotacao = [{"servico": c.get("name"), "id": c.get("id"), "preco": c.get("price"),
                "prazo_dias": c.get("delivery_range"), "erro": c.get("error")}
               for c in (cot if isinstance(cot, list) else []) if c.get("id") in (1, 2, 17)]
    saida = {"ok": True, "versao": VERSAO, "ambiente": ENV, "destinatario": {
                 "nome": nome, "cpf": _digitos(cpf), "telefone": _digitos(telefone), "cep": cep_d, **end,
                 "numero": numero, "complemento": complemento},
             "caixa": {"altura": altura_cm, "largura": largura_cm, "comprimento": comprimento_cm, "peso_kg": peso_kg},
             "valor_seguro": valor_seguro, "conteudo": conteudo, "cotacao": cotacao, "avisos": avisos}
    letra = servico.strip().upper()
    if not letra or not criar_no_carrinho:
        saida["carrinho"] = "nao criado"
        return saida
    if letra not in SERVICO_POR_LETRA:
        saida.update(ok=False, erros=["servico deve ser 'P' (PAC) ou 'S' (SEDEX)"])
        return saida
    sid = SERVICO_POR_LETRA[letra]
    sel = next((c for c in cotacao if c["id"] == sid), None)
    if not sel or sel.get("erro"):
        saida.update(ok=False, erros=[f"{'PAC' if sid == 1 else 'SEDEX'} indisponivel: " + str((sel or {}).get("erro", "sem cotacao"))])
        return saida
    rem, faltam = _remetente()
    if faltam:
        saida.update(ok=False, erros=["Remetente incompleto: " + ", ".join(faltam)])
        return saida
    to = {"name": nome, "phone": _digitos(telefone), "document": _digitos(cpf), "address": end["rua"],
          "number": numero, "complement": complemento, "district": end["bairro"], "city": end["cidade"],
          "state_abbr": end["uf"], "country_id": "BR", "postal_code": cep_d}
    if email:
        to["email"] = email
    item = {"service": sid, "from": rem, "to": to,
            "products": [{"name": conteudo, "quantity": 1, "unitary_value": valor_seguro}],
            "volumes": [{"height": altura_cm, "width": largura_cm, "length": comprimento_cm, "weight": peso_kg}],
            "options": {"insurance_value": valor_seguro, "receipt": False, "own_hand": False,
                        "reverse": False, "non_commercial": nao_comercial}}
    if AGENCIA:
        item["agency"] = int(AGENCIA)
    resp = api("POST", "me/cart", item)
    saida["carrinho"] = {"order_id": resp.get("id"), "protocolo": resp.get("protocol"), "servico": sel["servico"],
                         "preco": resp.get("price"), "status": resp.get("status"), "peso_cubado": resp.get("billed_weight")}
    return saida


def _remetente_cep():
    rem, _ = _remetente()
    return rem["postal_code"]


if __name__ == "__main__":
    mcp.run()
