# PokeIdle Manager 6.6.0: relatório de saúde

## Verificações

| Verificação | Resultado |
|---|---|
| Testes do motor (Python) | 889 passaram, 1 pulado |
| Testes do painel | 48 passaram |
| Testes do Electron | 30 passaram |
| `tsc --noEmit` | sem erros |
| App empacotado (`win-unpacked`) | abre, login e admin respondem, encerra sem deixar processo, 0 erros no log |
| Telas em modo demonstração | alerta de prejuízo, Prey, Mercado, pausa manual, cartão compacto e troca rápida de abas |

## Encontrado e corrigido

| Problema | Correção |
|---|---|
| Limite de 80 itens por perfil de venda | Removido |
| Nenhuma proteção contra venda muito abaixo do mercado | Anúncio bloqueado abaixo de 70%, também na revenda da Arbitragem |
| Desligar uma venda no meio do ciclo não parava os anúncios já em andamento | A regra é conferida antes de cada anúncio |
| Atualizações parciais do jogo (Pokémon e Pokédex) eram ignoradas pelo bot | Agora são aplicadas |
| O "desistir" enviado pelo próprio bot poderia ser lido como clique seu | Comandos do bot são separados dos seus |
| Dois cliques na Prey podiam pedir a mesma troca paga duas vezes | O segundo pedido é recusado enquanto o primeiro não termina |
| `bot.log` sem limite (87 MB neste computador) | Gira em 10 MB, guardando uma cópia em `bot.log.1` |
| Mais de 95% do log eram linhas de cada bola e cada abate | Saíram do log normal; capturas continuam registradas |
| Queda de conexão registrada como erro, com rastro completo (mais de 150 vezes) | Uma linha de aviso |
| Animações e desfoque empilhados (provável causa da sub-aba travada) | Removidos; cada aba é montada na hora |
| Cartão minimizado esticava junto com o vizinho | Alinhamento pelo topo |
| Trocar de aba derrubava o painel (erro desta própria versão, visto na demonstração) | Corrigido antes de gerar o instalador |

## O que não foi verificado no jogo real

- Prey (rolar, escolher, caçar): os comandos vieram do cliente público do jogo e só foram testados com um jogo simulado. Na primeira vez, use uma rolagem gratuita em uma conta e confira no jogo antes de gastar ouro.
- Pausa ao clicar em "Desistir do Combate" na janela do jogo.
- A sub-aba travada: não consegui reproduzir antes da mudança.
- O instalador não foi instalado neste computador.

## Observado e não alterado

- As 283 compras "sem confirmação" foram investigadas depois do instalador 6.6.0 (ver a seção abaixo).
- O painel escuta na rede local (`0.0.0.0`) por HTTP, para acesso pelo celular. Para restringir a este PC: `TELEMETRY_HOST=127.0.0.1` no `.env` da pasta de dados.
- Uma vez o painel não subiu porque a porta 8080 estava ocupada.

## Compras sem confirmação

O jogo ignora em silêncio um pedido que o ouro da conta não paga. As 283 recusas foram todas da mesma conta.

| Quantas | Causa | Situação |
|---|---|---|
| 267 | Versão anterior do bot pedia o lote inteiro sem conferir o ouro | Já corrigido antes: nenhuma recusa dessas depois que o limite por ouro entrou |
| 16 | Max Revive: o bot calculava com 2.500, o jogo cobra 5.000 (8 compras confirmadas, todas a 5.000) | Preço corrigido no código, com teste. Entra no instalador **6.6.1** (não está no 6.6.0) |

Depois da correção do preço: 891 testes do motor passaram, 1 pulado.

## Como as regras ficaram

- Preço de referência da trava: o maior entre a média de 7 dias e o menor anúncio de outro jogador (anúncios mais de 50% acima da média são ignorados). Sem dado de mercado, o preço fixo também pede confirmação.
- "Apenas itens listados" mostra o que as suas contas têm anunciado agora.
- O bot nunca rola a Prey sozinho.

## Dados

Contas, perfis e sessões não mudam de formato de forma incompatível. Na primeira abertura com o log acima de 10 MB, o `bot.log` atual vira `bot.log.1`; ele é descartado só na rotação seguinte.
