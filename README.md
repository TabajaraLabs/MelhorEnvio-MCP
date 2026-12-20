# MelhorEnvio-MCP

Servidor [MCP](https://modelcontextprotocol.io) (Model Context Protocol) em Python para a **API v2 do Melhor Envio**.
Permite que um assistente como o Claude cote frete, monte o carrinho, compre, gere e imprima etiquetas e rastreie envios.
Funciona tambem para importar uma planilha de destinatarios e criar uma etiqueta por linha.

> Projeto da comunidade, nao oficial. Nao e afiliado ao Melhor Envio.

## Instalar
```
pip install -r requirements.txt
```
Usa `mcp` 1.x (`FastMCP`); o `mcp` 2.x mudou a API, por isso o pin `<2`.

## Criar o app e o token
1. No Melhor Envio: Integracoes > Area Dev > Cadastrar aplicativo. **Teste primeiro no sandbox** (`app-sandbox.melhorenvio.com.br`, com `MELHORENVIO_ENV=sandbox`).
2. O painel so aceita callback `https`. Use `https://<ambiente>.melhorenvio.com.br/callback` (abre uma pagina 404; e normal, so precisamos do `code` na barra de enderecos).
3. Defina as variaveis e rode o assistente de OAuth (PowerShell):
   ```
   $env:MELHORENVIO_ENV="sandbox"            # ou production
   $env:MELHORENVIO_USER_AGENT="Meu App MCP (seu@email.com)"
   $env:MELHORENVIO_CLIENT_ID="<id do app>"
   python oauth_helper.py                    # pede o Client Secret sem mostrar na tela
   ```
   Isso grava `token.json` ao lado do script. **Nunca commite nem compartilhe `token.json`**: ele da acesso a sua conta. O servidor renova o token sozinho (precisa de `MELHORENVIO_CLIENT_ID` e `MELHORENVIO_CLIENT_SECRET` no ambiente).
   Alternativa rapida: token pessoal do painel em `MELHORENVIO_TOKEN`.

## Registrar no Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "melhor-envio": {
      "command": "python",
      "args": ["C:\\caminho\\para\\melhor_envio_mcp.py"],
      "env": {
        "MELHORENVIO_USER_AGENT": "Meu App MCP (seu@email.com)",
        "MELHORENVIO_ENV": "sandbox",
        "MELHORENVIO_CLIENT_ID": "...",
        "MELHORENVIO_CLIENT_SECRET": "..."
      }
    }
  }
}
```
Variaveis: `MELHORENVIO_ENV` (`sandbox` ou `production`, padrao `production`), `MELHORENVIO_USER_AGENT` (obrigatorio), `MELHORENVIO_TOKEN`, `MELHORENVIO_CLIENT_ID/SECRET`, `MELHORENVIO_AGENCY` (veja abaixo).

## Ferramentas
- **Consulta:** `me_versao`, `me_usuario`, `me_saldo`, `me_enderecos_remetente`, `me_servicos`, `me_calcular_frete`.
- **Carrinho:** `me_adicionar_ao_carrinho`, `me_listar_carrinho`, `me_remover_do_carrinho`, `me_planilha_para_carrinho`, `me_etiqueta_avulsa`.
- **Compra e etiqueta:** `me_comprar_etiquetas`, `me_gerar_etiquetas`, `me_imprimir_etiquetas`, `me_cancelar_etiqueta`.
- **Acompanhamento:** `me_buscar_etiquetas`, `me_detalhar_etiqueta`, `me_rastrear`, `me_api_get` (GET generico).

Fluxo: cotar > carrinho > **comprar** > gerar > imprimir. A geracao e assincrona; o PDF pode levar alguns segundos.

## Seguranca
- `me_comprar_etiquetas` **gasta saldo real em producao**. Exige `total_confirmado` igual a soma do carrinho; se divergir, recusa e nada e comprado. O assistente deve sempre mostrar a lista e o total e receber um "sim" explicito antes.
- `me_planilha_para_carrinho` comeca em `simular=True` e nunca paga: no maximo coloca no carrinho.
- Nenhuma senha passa pelo servidor; so o token OAuth.

## Etiqueta avulsa (`me_etiqueta_avulsa`)
Prepara UMA etiqueta fora de planilha: valida os digitos do CPF, confere/completa o endereco pelo ViaCEP, checa os limites dos Correios (30 kg, lado max 100 cm, soma max 200 cm), cota PAC/SEDEX/Mini Envios e, com `servico` = `P` ou `S` e `criar_no_carrinho=True`, cria a etiqueta no carrinho. Nunca paga; a compra e so por `me_comprar_etiquetas`. Padrao: envio nao comercial com declaracao de conteudo.

## Planilha (`me_planilha_para_carrinho`)
Primeira aba `.xlsx`; colunas lidas pelo cabecalho: `Nome`, `CPF`, `Telefone`, `Email`, `CEP`, `Rua`, `Numero`, `Complemento`, `Bairro`, `Cidade`, `UF`, `Envio (P/S)` (P = PAC, S = SEDEX; vazio = a linha e ignorada) e, opcionalmente, `Ref` (rotulo da linha; senao usa o numero da linha).
**CPF/CNPJ do destinatario e obrigatorio** (a API devolve 422 sem ele). O remetente vem da conta autenticada (`GET me` + primeiro endereco de `me/addresses`). Padroes: caixa 16x11x3 cm, 500 g, item "Produto" a R$ 1,00, envio nao comercial; ajuste `pacote`, `descricao_produto` e `valor_declarado`. Antes de incluir, a ferramenta cota o servico escolhido e pula a linha se a transportadora nao atende o CEP (o PAC, por exemplo, nem sempre atende).

## Armadilha conhecida: HTTP 500 no carrinho do sandbox
No **sandbox**, `POST /me/cart` responde `500 "Houve um erro ao salvar o pedido no carrinho."` se o corpo nao tiver o campo `agency`. Este servidor envia `agency: 1` por padrao no sandbox. Em producao o campo vai vazio, a menos que voce defina `MELHORENVIO_AGENCY` (id de uma agencia; veja `GET me/shipment/agencies`). Cotacao e leitura do carrinho funcionam sem ele.

## Status
Testado de ponta a ponta no **sandbox**: cotacao, carrinho (inclusive por planilha), compra, geracao e link de impressao. **Nao foi testado em producao**; comece pelo sandbox e confira o primeiro envio real antes de usar em volume.

## Licenca
MIT (uso livre, inclusive comercial). Veja `LICENSE`.

## Licença

Conteúdo original sob **CC BY‑NC 4.0**: uso livre, inclusive em outros projetos, **desde que citada a origem (Tabajara Labs)** e **sem fins comerciais**. Detalhes em [`LICENCA.md`](LICENCA.md); texto legal em `LICENSE`. Material de terceiros mantém as licenças originais.
