# Atualizar sem reinstalar

O app roda direto desta pasta. Não precisa mais gerar nem rodar instalador.

## Uma vez só
1. Dê dois cliques em `instalar.bat`. Ele cria o ambiente Python e o atalho **PokeIdle Bot**.
2. Feche o PokeIdle Manager antigo (ícone perto do relógio → Sair).
3. Abra o **PokeIdle Bot**. As contas já aparecem.
4. Se estiver tudo certo, pode desinstalar o programa antigo. Desinstalar não apaga seus dados.

## Cada atualização
| Como a atualização chegou | O que fazer |
|---|---|
| Os arquivos já foram trocados na pasta | Clique em **Atualizar** no topo do app |
| Um `.zip` | Coloque em `atualizacoes\` e clique em **Atualizar** |
| O app não abre | Rode `atualizar.bat` |

Se só a tela mudou, ela recarrega e as contas continuam conectadas. Se o código do bot mudou, o app
reinicia e as contas reconectam em alguns segundos.

## Onde ficam as coisas
- **Seus dados** (contas, tokens, perfis, Torre, regras de venda): `%LOCALAPPDATA%\PokeIdleManager`.
  Nenhuma atualização escreve ali.
- **Backup dos dados:** `%LOCALAPPDATA%\PokeIdleManager\backups` (os 10 últimos).
- **Arquivos substituídos por um `.zip`:** `backups\` nesta pasta.
