# Instalação passo a passo

Este guia leva você do zero até o painel funcionando no **Windows**. Se algo não funcionar, veja [Problemas comuns](#problemas-comuns) no final.

## Jeito mais fácil: app do Windows

Para quem usa o **Windows** e não quer instalar Git, Python nem Node:

1. Baixe o `PokeIdleManager-Setup-<versão>.exe` na [página de Releases](https://github.com/lunetechltda-pixel/pokemanage/releases/latest) e instale (não pede administrador).
2. Abra o **PokeIdle Manager**: o painel abre na própria janela e o ícone fica na bandeja, perto do relógio.
3. Em **Configurações → Adicionar conta**, use **Entrar com o jogo**: o jogo abre numa janela, você entra na conta
   (e-mail, Discord ou Google) e o painel lê a sessão sozinho. Não precisa copiar token.
4. **Acesso de longe (Tailscale):** o app já escuta na rede, então com o Tailscale instalado no PC e no celular
   basta abrir `http://IP-DO-TAILSCALE:8080` (o IP aparece no app do Tailscale). Na primeira vez que o Windows
   perguntar sobre o Firewall, permita em **redes privadas**. O painel sempre pede a senha. Em Wi-Fi público,
   use só pelo Tailscale e, se preferir que o painel fique só neste PC, crie o arquivo
   `%LOCALAPPDATA%\PokeIdleManager\.env` com a linha `TELEMETRY_HOST=127.0.0.1`.
5. Atualizações: o painel avisa quando sai versão nova e atualiza com um clique, sem baixar nada à mão.

O Windows pode mostrar o aviso "O Windows protegeu o computador" na primeira vez, porque o instalador não é
assinado: clique em **Mais informações → Executar assim mesmo**. Suas contas ficam em
`%LOCALAPPDATA%\PokeIdleManager` e continuam lá ao atualizar ou reinstalar.

O restante deste guia é para quem prefere instalar pelo código.

## Antes de começar

- **Use uma pasta nova.** Não reaproveite pastas ou arquivos `.env` de outras instalações:
  eles podem conter tokens de contas que já estão rodando em outro lugar.
- **A mesma conta não pode rodar em dois lugares ao mesmo tempo** (por exemplo, em dois
  computadores). O jogo derruba uma das conexões (login externo).
- O jogo permite até **4 contas por pessoa**. O bot gerencia no máximo 4.

## Requisitos

| Programa | Versão | Para quê |
|---|---|---|
| Git | qualquer | baixar e atualizar o projeto |
| Python | 3.12 ou mais novo | rodar o bot (no Windows, marque **"Add python.exe to PATH"** ao instalar) |
| Node.js | 18 ou mais novo | compilar o dashboard (só na instalação e nas atualizações). **Opcional:** sem o Node, o script baixa o dashboard já compilado da página de Releases do projeto |

Confira no PowerShell; cada comando deve mostrar uma versão:

```
git --version
python --version
node --version
```

## Instalação rápida (recomendada)

Um script faz tudo: cria o ambiente, instala as dependências, compila o dashboard e inicia o
bot. Na primeira vez leva alguns minutos; depois inicia na hora.

### Windows

1. Baixe o projeto (PowerShell):

   ```powershell
   cd C:\
   git clone https://github.com/lunetechltda-pixel/pokemanage.git pokeidle
   ```

2. Abra a pasta `C:\pokeidle` e dê **dois cliques em `iniciar.bat`**.

### O que acontece em seguida

Na **primeira vez**, abra `http://localhost:8080` e **crie uma senha** para o painel (mínimo de 8
caracteres). Depois siga para
[Adicionar sua primeira conta](#adicionar-sua-primeira-conta).

## Instalação manual (passo a passo, sem o script)

Faz exatamente o mesmo que o script, passo a passo. Útil para entender o que acontece ou se
o script falhar.

### Windows (PowerShell)

```powershell
cd C:\
git clone https://github.com/lunetechltda-pixel/pokemanage.git pokeidle
cd pokeidle

python -m venv venv
venv\Scripts\python -m pip install -r requirements.txt

cd web
npm ci
npm run build
cd ..
Copy-Item web\dist web_dist -Recurse

venv\Scripts\python main.py
```

## Adicionar sua primeira conta

1. No painel, abra a aba **Configurações** e clique em **Adicionar conta**.
2. Na aba **Bookmarklet (1 clique)**, arraste o botão **"⭐ Copiar conta Pokeidle"** para a
   barra de favoritos do navegador (no PC). Se a barra estiver escondida, mostre-a com
   `Ctrl+Shift+B`. Se não conseguir arrastar, use "copiar o endereço" e crie um favorito
   colando o texto em "URL".
3. Abra `pokeidle.io/app` no mesmo navegador, entre na conta e **clique no favorito**.
   Deve aparecer o aviso "Conta … copiada!". (Se o navegador bloquear o favorito, use a aba
   **Console (F12)** do painel.)
4. Volte ao painel, cole no campo e clique em **Testar e salvar**.
5. **Feche a aba do jogo sem clicar em "Sair".** Duas conexões da mesma conta se derrubam.

A sessão do jogo dura cerca de 30 dias; o bot guarda o token renovado sozinho. Se a conta
aparecer como **"Ação necessária"**, abra **Editar → Reimportar token** e repita o passo 3.

## Usar no dia a dia

| Quero… | Como fazer |
|---|---|
| Iniciar | dois cliques em `iniciar.bat` |
| Parar | feche a janela ou `Ctrl+C` |
| Atualizar o projeto | no PowerShell, na pasta: `.\iniciar.bat atualizar` |
| Fazer backup | copie a pasta `data\` |

O comando de atualizar baixa a versão nova (`git pull`) e recompila o dashboard. As contas
ficam salvas em `data/app.db`: **não publique nem compartilhe essa pasta**, ela guarda os
tokens.

## Atualização pelo painel

O painel consulta a página de Releases do projeto no GitHub sozinho a cada hora. Quando existe versão
nova, aparece um aviso no topo com **Ver novidades**, **Atualizar agora** e **Depois**. Em
**Configurações → Atualizações** há o botão **Verificar atualização**, para checar na hora.

Ao clicar em **Atualizar agora** o bot baixa o dashboard pronto, aplica o código da versão (`git merge`
da tag), instala as dependências e reinicia sozinho (se você iniciou pelo `iniciar.bat`;
senão, feche e abra de novo). As contas desconectam por alguns segundos e voltam
sozinhas. Se algo falhar no meio, a atualização é desfeita.

- Só funciona em cópias feitas com `git clone` e sem arquivos do projeto alterados. Quem baixou o
  zip vê o link da Release para baixar a versão nova.
- Nunca atualiza sem o seu clique. Seus dados (`data/`, `.env`) não são tocados.
- Para desligar a verificação, coloque `UPDATE_CHECK=0` no `.env`.

## Deixar rodando o tempo todo

O bot só roda enquanto a janela estiver aberta e o computador ligado. Minimize a janela para não
fechá-la sem querer. Para iniciar junto com o Windows, use o Agendador de Tarefas apontando para o
`iniciar.bat`.

## Problemas comuns

**Esqueci a senha do painel.** No computador onde o bot roda, na pasta do projeto, rode
`venv\Scripts\python main.py --reset-password` e abra o painel para criar uma senha nova. As contas continuam salvas.

**Quero criar a senha de outro computador.** O painel pede o
**código de configuração**, que aparece no console do bot.

**A porta 8080 já está em uso.** No mesmo `.env`, coloque `TELEMETRY_PORT=8081` (ou outro número).

**O `iniciar.bat` fecha rápido demais / mostra erro.** Abra o PowerShell na pasta e rode
`.\iniciar.bat` para ler a mensagem. As causas mais comuns são Python ou Node não instalados
(veja os [Requisitos](#requisitos)).

**`python` não é reconhecido (Windows).** Reinstale o Python marcando "Add python.exe to PATH".
O `iniciar.bat` também reconhece o comando `py`.

**`npm` não é reconhecido.** Sem o Node.js, o `iniciar.bat` tenta baixar o
dashboard já compilado da última Release. Se isso falhar (sem Release publicada ou sem
internet), instale o Node.js, abra um terminal novo e rode o script de novo.

**A conta fica "Pausada" com "login externo".** Alguém usa a conta em outro lugar (jogo aberto
no navegador, app no celular ou outro bot). Feche essa sessão; o bot tenta de novo a cada
5 minutos.

**"Provedor de rede banido pelo jogo" ao usar proxy.** O jogo recusa o provedor desse proxy
(comum em proxies de datacenter). Remova o proxy da conta ou use outro, de preferência
residencial.

**O painel mostra versão antiga depois de atualizar.** Feche e abra a aba; o painel guarda uma
cópia em cache.
