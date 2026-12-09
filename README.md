# WhatsApp Fase 2 — Atendimento automático por palavra-chave (Cloud API)

Número do atendimento: **+55 11 93926-7033** — o link na bio do Instagram já aponta para `https://wa.me/5511939267033`.

> **Status: protótipo pronto, nada ativado.** Nenhum número foi registrado, nenhum app Meta foi criado, nenhuma mensagem foi enviada. Tudo abaixo é preparação + código testado localmente. A ativação depende de passos que só o Lucas pode fazer (conta Meta, telefone, pagamento).

## O que está pronto

- `app.py` — webhook em **Python, só biblioteca padrão** (sem Flask/FastAPI — nenhum dos dois está instalado nesta VM). Endpoints:
  - `GET /webhook` — verificação do Meta (`hub.mode=subscribe`, `hub.verify_token`, `hub.challenge`).
  - `POST /webhook` — recebe mensagens, verifica assinatura `X-Hub-Signature-256` (quando `APP_SECRET` está configurado), ignora não-texto e duplicatas (dedupe por `message id`, persistido em `seen_ids.json`), responde pela Cloud API.
- `keywords.json` — mapa editável palavra → resposta (sem mexer no código):
  - `OPENWORKER` → link https://github.com/andrewyng/openworker
  - `ORCA` → link https://github.com/stablyai/orca
  - `1` → último projeto · `2` → todos os projetos (https://github.com/lucassantoss4) · `3` → parceria · `4` → falar com o Lucas
  - Saudações (`oi`, `olá`, `bom dia`…) → menu de boas-vindas. Qualquer outra coisa → mensagem de ajuda com o menu.
  - A comparação ignora maiúsculas/minúsculas, acentos e pontuação (`Orca!` funciona).
- `test_webhook.py` — 12 testes locais, todos passando em 09/12/2026 (verificação GET ok/errada, POST OPENWORKER, dedupe, saudação, imagem ignorada, conteúdo das respostas). Rodar com `python3 test_webhook.py`.
- Log: cada mensagem recebida/enviada vai para `messages.jsonl` (JSON, uma linha por evento, com data, direção, `message_id`, número do remetente e texto). Os arquivos de log ficam só nesta pasta — nada de número de telefone no nome de arquivo.

## Como rodar (local / teste)

```bash
cd ~/workspace/whatsapp-bot
VERIFY_TOKEN='um-token-secreto-qualquer' DRY_RUN=1 PORT=8000 python3 app.py
python3 test_webhook.py   # em outro terminal
```

Variáveis de ambiente (nunca coloque token real no código):

| Variável | O que é |
|---|---|
| `WHATSAPP_TOKEN` | Token permanente (system user). **Não** use o token temporário da tela de API Setup — ele expira em ~24h. |
| `PHONE_NUMBER_ID` | ID do número, copiado em WhatsApp → API Setup. |
| `VERIFY_TOKEN` | Frase secreta inventada por você; tem que ser a mesma cadastrada no Meta. |
| `APP_SECRET` | Opcional, mas recomendado: segredo do app (App settings → Basic) para validar a assinatura do webhook. |
| `GRAPH_API_VERSION` | Padrão `v23.0`. |
| `PORT` | Padrão `8000`. |
| `DRY_RUN=1` | Registra as respostas no log sem chamar o Meta (para testes). |

## Como expor o webhook para o Meta (URL pública HTTPS)

O Meta só aceita callback **HTTPS público**. Nesta VM, verificado em 09/12/2026:

- **Tailscale: não serve.** O cliente da VM só faz conexões de saída, não aceita nenhuma conexão de entrada nem hospeda nada.
- **Cloudflare: conector não conectado** (`status` retornou `not_connected`, sem configuração). É uma rota viável depois de conectar: instalar o `cloudflared` (gratuito, Cloudflare Tunnel) e expor `localhost:8000`.
- **Opções viáveis:** `cloudflared` (Cloudflare Tunnel, grátis) apontando para a porta local, ou hospedar o `app.py` num serviço com HTTPS público (ex.: Render, Railway, Fly.io — planos gratuitos existem; confirme o plano vigente na hora). O `ngrok` também funciona para testes, mas a URL muda a cada reinício — não use em produção.

Nenhuma dessas ferramentas foi instalada aqui; a escolha é do Lucas na hora de ativar.

## O que a pesquisa encontrou (Cloud API oficial, 2026)

### Setup (ordem)
1. Conta de desenvolvedor Meta + **portfólio de negócios** (Meta Business) com nome legal, endereço e site — dados incompletos podem travar a conta.
2. Criar o app em `developers.facebook.com` → caso de uso **“Connect with customers through WhatsApp”** → adicionar o produto WhatsApp. O Meta cria automaticamente uma **conta e um número de teste** (limites relaxados, sem pagamento) — use-o primeiro: ele só pode mandar mensagem para até 5 números verificados.
3. **Token permanente:** o token da tela de API Setup expira em ~24h. O certo é criar um **system user** em Business Settings → Users → System users, dar acesso ao app e às contas, e gerar um token com `business_management`, `whatsapp_business_management` e `whatsapp_business_messaging`. O Meta mostra o token **uma única vez**.
4. **Webhook:** em WhatsApp → Configuration, colar a URL pública (`https://…/webhook`), o mesmo `VERIFY_TOKEN`, verificar e assinar o campo **`messages`**.
5. **Registrar o número:** adicionar o número no WhatsApp Manager, confirmar por SMS/ligação e registrar via API com o PIN de 6 dígitos da verificação em duas etapas. **Só adicionar e verificar não basta — sem o registro, o número não envia.**
6. **Pagamento:** adicionar forma de pagamento ao Messaging account no Billing Hub.

### O número e o app — o passo arriscado ⚠️
- **Migração total (padrão):** um número ativo no WhatsApp/WhatsApp Business **não pode** ser registrado na Cloud API sem antes sair do app. É preciso **apagar a conta no app** (Configurações → Conta → Apagar minha conta), esperar até ~3 minutos, e registrar na API. Consequências: o **histórico de conversas não migra** (fica no aparelho/backup; faça backup/exporte antes), o perfil comercial precisa ser recriado na API, e o número **não volta para o app** sem antes ser removido (deregister) da Cloud API. As ferramentas do app (saudação, ausência, respostas rápidas, catálogo, grupos) **não existem** na API — o bot passa a ser o atendimento.
- **Coexistência (alternativa, verificar elegibilidade):** o Meta oferece, para números do WhatsApp Business app, um modo em que **o mesmo número roda no app e na Cloud API ao mesmo tempo**, via Embedded Signup de um parceiro (Solution Partner/Tech Provider) — não é o fluxo direto de “adicionar número” no painel. Limites conhecidos: throughput fixo de **20 mensagens/segundo** (contra 80 na API pura), mensagens temporárias / visualização única / localização ao vivo desligadas em conversas 1:1, listas de transmissão viram somente leitura, grupos não sincronizam, todos os dispositivos vinculados são desvinculados na ativação, o app precisa ser usado regularmente (desconexão após ~14 dias sem uso no aparelho principal) e não há selo de conta oficial (OBA). **Não é garantido para todo número/região — o Meta valida na hora do cadastro.** Se a coexistência for a escolha, ela precisa ser feita **antes** de qualquer migração total.
- **Terceira opção:** um **segundo número** só para o bot (chip/eSIM ou número virtual que receba SMS/ligação). O número pessoal continua no app, sem migração nenhuma.

### Janela de 24h e templates
- Quando um cliente escreve, abre uma **janela de atendimento de 24h** (renova a cada mensagem dele). **Dentro** da janela, o bot pode mandar texto livre. **Fora** dela, só **template pré-aprovado** pelo Meta — texto livre falha com erro `131047`. O protótipo registra esse erro no log e não tenta reenviar.
- Templates têm 3 categorias: **Marketing** (promoções), **Utility** (avisos sobre algo já iniciado) e **Authentication** (códigos). Para este bot, o único template que faria sentido é um de **Utility** para reenviar o link fora da janela (ex.: “Aqui está o link do projeto que você pediu: {{1}}”) — precisa ser criado e aprovado no WhatsApp Manager antes de usar.
- Como o fluxo aqui é **sempre resposta a quem escreveu primeiro**, quase tudo cai dentro da janela. Template só seria necessário se o Lucas quiser mandar mensagem depois de 24h sem resposta do cliente.

### Limites
- **Throughput:** 80 mensagens/segundo por número (API pura); 20 msg/s em coexistência.
- **Mensagens para o mesmo usuário:** ~1 a cada 6 segundos.
- **API:** 200 requisições/hora por WABA por padrão; sobe para 5.000 após registrar um número.
- **Tier de envio (mensagens iniciadas pela empresa, fora da janela):** portfólio novo começa em **250 clientes únicos / 24h**; sobe para 2.000 com verificação do negócio ou volume, depois 10.000 / 100.000 / ilimitado. **Respostas dentro da janela não contam para esse limite.**

### Preço — Brasil (vigente desde 01/10/2026, verificar no painel do Meta na ativação)
- Cobrança **por mensagem entregue**, por categoria e país do destinatário. Mensagens recebidas são sempre grátis.
- **Service** (resposta livre dentro da janela): **1.000 grátis por número/mês**; depois **US$ 0,0068** por mensagem no Brasil.
- **Utility / Authentication:** US$ 0,0068 por mensagem no Brasil.
- **Marketing:** US$ 0,0625 por mensagem no Brasil.
- Na prática, com o volume atual do Lucas (dezenas de conversas/mês), o custo Meta ficaria em **US$ 0** — mas a **forma de pagamento ainda é obrigatória** no Billing Hub, porque sem ela o Meta não entrega mensagens além das 1.000 gratuitas.

## Checklist de ativação — só o Lucas pode fazer (em ordem)

- [ ] **0. DECIDIR O NÚMERO (decisão aberta)** — (a) migrar o 93926-7033 para a API (sai do app — ver riscos acima); (b) tentar **Coexistência** no mesmo número (manter app + API, verificar elegibilidade no cadastro); ou (c) usar um **segundo número** só para o bot. Recomendação: se o WhatsApp pessoal/Business é importante no dia a dia, prefira (b) ou (c).
- [ ] **1. Backup** — no app, Configurações → Conversas → Backup (Google Drive/iCloud) e exporte as conversas importantes. O backup **não** volta para a API.
- [ ] **2. Portfólio Meta Business** — criar/completar em `business.facebook.com` (nome legal, endereço, site).
- [ ] **3. App Meta** — em `developers.facebook.com`, criar app → “Connect with customers through WhatsApp” → testar com o **número de teste** do Meta (manda para até 5 números).
- [ ] **4. Webhook no ar** — subir o `app.py` num host com HTTPS público e testar a verificação (o `test_webhook.py` cobre o comportamento local).
- [ ] **5. Webhook no Meta** — WhatsApp → Configuration: colar a URL, o `VERIFY_TOKEN` e assinar o campo `messages`.
- [ ] **6. Token permanente** — criar system user e gerar o token (guardar num local seguro; o Meta só mostra uma vez).
- [ ] **7. Pagamento** — adicionar forma de pagamento no Billing Hub do Messaging account.
- [ ] **8. Verificação do negócio + nome de exibição** — enviar documentos se o Meta pedir; o nome de exibição precisa corresponder ao negócio.
- [ ] **9. Template (opcional, recomendado)** — criar e aguardar aprovação de um template Utility para reenvio do link fora da janela de 24h.
- [ ] **10. ⚠️ REGISTRAR O NÚMERO (irreversível sem deregister)** — só aqui o número sai do app (na migração total). Confirmar por SMS/ligação + PIN de 6 dígitos. **Se escolheu Coexistência, este passo é o fluxo do parceiro, não a exclusão da conta.**
- [ ] **11. Teste de ponta a ponta** — de outro celular, mandar `OPENWORKER` para o número e conferir a resposta com o link; conferir `messages.jsonl`.
- [ ] **12. Manutenção** — a cada novo post no Instagram, adicionar a palavra-chave e o link em `keywords.json` (mesmo mapa do Instagram) e reiniciar o bot.

## Fontes (consultadas em 09/12/2026)

- Setup Cloud API passo a passo: https://usetenashi.com/blog/whatsapp-cloud-api-setup
- Setup (app, número, token permanente, webhook): https://www.leadcedar.com/help/connecting-whatsapp
- Acesso à API e requisitos de número: https://vectalk.com.br/blog/en/how-to-get-whatsapp-api-access/
- Preço Brasil (out/2026, 1.000 service grátis, US$ 0,0068): https://aissist.io/insights/whatsapp-business-api-pricing
- Preço Brasil (mesmos valores): https://chatfuel.com/blog/whatsapp-bot-small-business-brazil
- Migração de número do app para a API: https://360dialog.com/blog/whatsapp-business-app-api-migration/
- Migração (apagar conta, ~3 min): https://help.gohighlevel.com/support/solutions/articles/155000007590-how-to-migrate-your-existing-whatsapp-account-to-whatsapp-cloud-api
- Coexistência (limites, 20 msg/s, o que desliga): https://www.chatdaddy.tech/blog/whatsapp-coexistence-what-you-keep-and-lose
- Coexistência (limitações): https://medium.com/@contact_70052/whatsapp-coexistence-limitations-to-know-before-you-switch-it-on-3b73b4a924f4
- Janela de 24h, templates e limites: https://www.plugkit.co/blog/whatsapp-automation/
- Rate limits e tiers: https://www.conferbot.com/limits/whatsapp

Nota: a documentação oficial do Meta (`developers.facebook.com/docs/whatsapp/cloud-api/get-started`) retornou 403 ao ser acessada durante esta pesquisa — os valores acima vêm de guias secundários que citam a documentação do Meta e foram conferidos em dezembro/2026. **Confirme preço, limites e elegibilidade de Coexistência no painel do Meta no momento da ativação**, pois o Meta altera essas páginas com frequência.
