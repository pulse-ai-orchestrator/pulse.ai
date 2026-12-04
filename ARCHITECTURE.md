# Arquitetura do Pulse

Documento para quem está chegando no projeto (incluindo quem ainda não domina Python).

## O que é o Pulse

O **Pulse é um orquestrador de agentes de IA**. A responsabilidade dele é uma só:

> **apontar qual agente roda agora e quando.**

Ele não sabe o que o agente faz. Não lê o que o agente produziu, não valida
formato, não espera arquivo com nome conhecido. Workflows, steps e agentes são
**dado em SQLite**, não código — e é por isso que o pacote Python não contém
nenhum `.md`, `.yaml` ou prompt de domínio.

Você interage pela **TUI** (terminal, feita com Textual). Quem executa é o
**Engine** (processo em background, o *daemon*).

```
Você digita `pulse`
        │
        ▼
   CLI / TUI  ───HTTP/UDS──►  Engine (daemon)  ───ACP──►  runtime
   (só tela)                  (orquestrador)              (cursor | claude | codex)
                                    │                          │
                                    ▼                          ▼
                              ~/.pulse/pulse.db          arquivos no workspace
                              (tudo do Pulse)            (só o agente escreve)
```

### Analogia rápida

| Peça | É como… |
|------|---------|
| CLI / TUI | App no celular |
| Engine | Servidor / backend |
| Contrato HTTP | API REST entre app e servidor |
| ACP | Canal de conversa com o agente |
| `~/.pulse/pulse.db` | Banco de dados da aplicação |
| Workflow | Uma receita gravada no banco, não um recurso do código |

---

## Princípios

1. **Agnóstico ao agente** — nenhum workflow, step ou prompt de domínio no
   pacote. O Pulse sequencia steps e lê um desfecho de aprovação; o resto é dado.
2. **Nada em arquivo, exceto artefato** — config, definições e estado vivem em
   `~/.pulse/pulse.db`. O único conteúdo em disco é o que o **agente** escreve, e
   desse o Pulse guarda só o caminho. A única exceção é o `git worktree` de uma
   run isolada (§Onde a run trabalha): diretório criado pelo git, em
   `~/.pulse/worktrees/`, e nunca conteúdo escrito pelo Pulse.
3. **Daemon = verdade única** — runs, config efetiva e estado vivem no Engine.
4. **CLI é cliente fino** — a TUI não executa, não lê SQLite, não resolve
   config nem roda checks: tudo passa pela API (`pulse/tui/engine.py`). O
   contrato do import-linter barra também as cadeias indiretas. Tela nunca sobe
   o daemon: ela lê no event loop, e subir um espera até 20 s. O `pulse` sobe o
   daemon uma vez, antes do onboarding e da TUI; sem ele, a tela mostra
   `EngineUnavailable` na hora.
5. **Um contrato, dois transportes** — mesmas rotas `/api/*` em **UDS**
   (`~/.pulse/daemon.sock`, CLI local) e **TCP** (`127.0.0.1:8787`, tooling e
   clientes futuros).
6. **Ports & Adapters** — o domínio e o motor dependem de interfaces
   (`StreamSink`, `PromptPort`, `RunRepository`, `AgentSession`, `Workspace`,
   `AgentProfiles`), não de Textual, SQLite, git ou ACP. Só o daemon sabe qual
   adapter está atrás de cada porta ([ADR 0002](docs/adr/0002-engine-depends-on-ports.md)).

Contrato OpenAPI: [`contracts/openapi.yaml`](contracts/openapi.yaml).

---

## 1. O modelo: workflow é dado

Esta é a mudança que define a arquitetura atual. Um workflow **não existe no
código** — existe como linhas em três tabelas de definição, e uma run gera linhas
em quatro tabelas de estado.

```
  DEFINIÇÃO (o que existe)              ESTADO (o que aconteceu)
  ────────────────────────              ────────────────────────
  workflow_defs                         runs
    id, label, description                id, workflow_id, workspace_root
    is_default                            user_prompt, title, description
                                          status, current_step, use_worktree
                                          atomic_commits, auto_pull_request
        │ 1..N                                │ 1..N
        ▼                                     ▼
  workflow_steps                        run_steps
    workflow_id, step_id                  run_id, step_id, position, label
    position, label                       agent_id, status, summary
    agent_id ──────┐                      acp_session_id, started_at, ended_at
    prompt_template│                          │
    requires_approval                         ├──► run_events
    requires_outcome, fan_out                 │
        ┌──────────┘                          │      kind, title, detail, tool_id
        ▼                                     │
  agent_defs                                  └──► run_artifacts
    id, label, runtime                               path, step_id
    model, permission_policy
    instructions
```

**Definição** é editável e vale para todas as runs futuras.
**Estado** é imutável depois do fato: `run_steps` copia `label` e `position` da
definição quando a run começa, para que editar o workflow depois não reescreva o
que já aconteceu.

### A configuração de fábrica é semente do banco

[`pulse/store/factory/`](pulse/store/factory/) roda com `INSERT OR IGNORE` na
primeira abertura do banco e grava os loops de fábrica (Nova spec, Correção
rápida, Setup do projeto, Analisar codebase, Executar) com os
agentes deles — sem runtime nem model fixos (vazio = "use o padrão da máquina").

`INSERT OR IGNORE` é o detalhe que importa: quem já editou não perde nada no
upgrade, e linha de fábrica apagada volta na abertura seguinte. Um step de
fábrica novo num loop já semeado empurra os seguintes uma posição para baixo,
para entrar na ordem certa.

Os playbooks e templates são `.md` dentro de `store/factory/` — ~8 mil linhas
que precisam ser revisáveis em diff. **Semente não é catálogo:** eles viram linha
uma vez e nunca mais são lidos; o motor lê as tabelas, e nenhum módulo fora de
`store/db.py` importa a fábrica (`test_domain_markdown_lives_only_in_the_factory_seed`
falha se isso mudar).

### Id desconhecido não existe

Não há catálogo em código, nem fallback. `get_workflow(id)` devolve `None`, o
motor levanta `UnknownWorkflow` e a API responde `404`.

Detalhe completo do modelo: [`docs/workflows.md`](docs/workflows.md).

---

## 2. O motor

[`pulse/orchestrator/engine.py`](pulse/orchestrator/engine.py) — uma função
pública, `run_workflow`, e nenhum `if workflow_id == ...`. Tudo o que o motor
faz no mundo passa pelas portas de `EnginePorts`, que o daemon monta em
[`run_engine`](pulse/daemon/runs.py):

```
run_engine(workflow_id, …)                daemon/runs.py — o único que conhece os adapters
  ├─ get_workflow(id)                     None → UnknownWorkflow (API: 404)
  ├─ resolve_config(workflow=id)          runtime, model, policy, cwd
  ├─ check_runtime_ready(runtime)         binário e auth antes de gastar sessão
  └─ run_workflow(definition, ports=EnginePorts(session, stream, runs, workspace, agents))
       │
       ├─ runs.create | runs.load         `runs` + N em `run_steps`
       ├─ prepare_workspace(…)            raiz ou worktree, pela porta Workspace
       ├─ session.open(cwd)               o agente sobe onde a run trabalha
       └─ para cada step ainda pendente:
            │
            ├─ control.checkpoint()       ◄── ponto de corte do parar
            ├─ agents.profile(agent_id)   model, política e instruções DESTE step
            ├─ session.use_agent(profile)
            ├─ render(step.prompt_template) com os valores da run
            ├─ requires_approval ? run_isolated_phase : run_isolated_prompt
            ├─ classify_outcome(…)        approve | adjust | skip | cancel
            ├─ parse_outcome(…)           done | blocked | skipped
            └─ record.deliver()/block()…  desfecho no agregado → runs.save(run)
```

Recusa antes do primeiro step (workflow sem step, worktree que não abre,
runtime indisponível) é exceção para quem chamou; o motor não imprime nada e
não sabe se há um terminal ou uma tela do outro lado.

### Sessão ACP isolada por step

Cada step abre e fecha a própria sessão. O agente do step seguinte **não herda o
contexto** do anterior — recebe só o resumo que o Pulse repassa em
`{{previous_summary}}`.

É isso que permite retomar uma run refazendo um step só e manter o contexto
pequeno num pipeline longo — e é o que abriria caminho para trocar de runtime
entre steps, que hoje ainda não acontece (ver §Fora de escopo).

### O que o motor interpreta da resposta

Quatro blocos cercados que o próprio Pulse especificou — nunca o conteúdo do que o
agente produziu, nunca um arquivo que ele escreveu.

**1. O questionário de aprovação**
([`pulse/replies/approval.py`](pulse/replies/approval.py)):

| Desfecho | Efeito |
|----------|--------|
| `approve` | step vira `done`, segue |
| `adjust` / `continue` | devolve a conversa ao agente com as respostas |
| `skip` | step vira `skipped` — não é falha |
| `cancel` | step não fechou; cai no menu de retry |

**2. O desfecho do step sem aprovação**
([`pulse/domain/outcome.py`](pulse/domain/outcome.py)). Um step tem
um portão só: onde há aprovação quem atesta a entrega é a pessoa; onde não há, é
o agente, no bloco `pulse:outcome`:

````text
```pulse:outcome
status: blocked
reason: falta a credencial do banco
needs: user
```
````

Antes desse bloco, fechar o turno bastava para o step virar `done` — um agente
que dizia "não consigo" era registrado como concluído e o step seguinte rodava
em cima de uma entrega que não existiu, em cascata. Agora: bloqueio sem
`needs: user` (e bloco esquecido) voltam uma vez para o próprio agente, na mesma
sessão, para ele destravar o que estiver ao alcance dele; o que sobra vira
`blocked` e **para a run** (`RUN_BLOCKED`, 131), que não é falha — nada quebrou,
a entrega é que não aconteceu. `requires_outcome = 0` desliga o protocolo por
step e devolve o comportamento antigo.

`status: skipped` (com `reason`) diz que o step **não se aplica** à tarefa. Vale
só onde a definição deixa: com `workflow_steps.skippable = 1` o step vira
`skipped` sem perguntar a ninguém — com ou sem aprovação —, o resumo fica e o
step seguinte recebe `previous_status = skipped`. Sem a coluna, a mesma
declaração vira `blocked` e a pessoa decide no menu. O motor só anexa o formato
ao prompt de step pulável. Na semente, só o PRD do `new-issue` é: pedido
puramente técnico vai direto para a Techspec.

O parser é estrito: o corpo do bloco não contém outra cerca e a cerca de
fechamento termina a linha. Assim uma cerca `pulse:outcome` aberta e citada de um
arquivo não engole o bloco real do agente; bloco malformado conta como ausente
(`tests/architecture/test_prompt_injection.py`).

**3. A lista de itens do fan-out**
([`pulse/orchestrator/fanout.py`](pulse/orchestrator/fanout.py)).

**4. O corpo do PR/MR** ([`pulse/replies/pull_request.py`](pulse/replies/pull_request.py)).
Na hora de abrir o draft, um turno só para isso devolve o markdown preenchido
em `pulse:pull-request`. O parser não lê os títulos das seções. Bloco ausente,
vazio, malformado ou grande demais, ou uma sessão que falha, não impede o
pedido: o corpo cai no template.

Falha ou não-aprovação abre **Refazer / Outro — dizer o que fazer / Parar**;
bloqueio abre o mesmo menu com **Pular este step** a mais. "Outro" injeta a
orientação do usuário no prompt da tentativa seguinte. Sem ninguém para
perguntar (CLI, daemon), os dois param a run: o que ninguém vê não segue
adiante sozinho.

A nova tentativa roda numa sessão que não lembra da anterior. Por isso o prompt
dela lista os arquivos que **este step** já gravou na rodada (`run_artifacts`
filtrado por `step_id`, a partir do `started_at` do step) e pede que o agente
continue ou sobrescreva esses arquivos em vez de criar outros. Assim o mesmo
artefato não sai duas vezes com nomes diferentes. Uma rodada nova de loop não é
retry: ela grava arquivos novos de propósito.

O prompt da nova tentativa também traz as respostas que a pessoa deu ao
questionário nas tentativas anteriores do step (`earlier_answers_block`), como
decisões já tomadas, para o agente não perguntar tudo de novo. Entram só as
rodadas que continuaram a conversa; aprovar, cancelar e pular não contam.
Quando o laço de aprovação esgota `MAX_PHASE_APPROVAL_TURNS`, o menu diz isso
em vez de "step não aprovado".

### Sair, voltar e parar

São três coisas diferentes, e só a última toca na run.

**Sair** (`q`/`Esc` no cockpit) fecha a tela. A run não é da tela: ela roda numa
thread do daemon, que é outro processo. Sair solta o stream SSE
([`EngineRunSession.detach`](pulse/client/run_session.py)) e **larga** a ponte de
prompts ([`PromptBridge.abandon`](pulse/tui/adapters/prompt_bridge.py)) em vez de
fechá-la — fechar resolveria a pergunta aberta com `None`, que para o agente é
"cancelado". Com `abandon` a pergunta continua pendente no daemon, esperando a
pessoa voltar; quem morre é a thread da tela, com `PromptAbandoned`.

É por isso que `PromptCorrelator.request` não tem prazo. O limite de uma hora que
existia ali matava a premissa: a pessoa saía, a pergunta expirava sozinha e o
agente recebia "cancelado" sem ninguém ter decidido nada.

**Voltar** é anexar à run viva, e a porta é o **Histórico** — que é onde as runs
já moravam. Ele passa a listar as `executando` no topo (`HistoryCatalog.list_items`
reordena, de forma estável, mantendo a mais recente primeiro dentro de cada
grupo) e abre ao vivo, em vez da página estática, aquela que o daemon ainda tem
(`GET /api/runs`). A Home não lista run nenhuma: ela é o menu do que se pode
começar, e uma lista que muda sozinha ali competia com isso.

Reabrir **não reidrata do banco**: o `EventBus` reenvia todo
o histórico da run antes do vivo, então o mesmo `CockpitSink` que desenharia a
run ao vivo a reconstrói inteira, pelo mesmo caminho. O marcador
`stream.replay_end` separa passado de presente, e serve para duas coisas:

- não reabrir pergunta já respondida — no replay o `prompt.request` é guardado e
  o `prompt.answered` o descarta; só o que sobra no fim está vivo;
- acertar o relógio ([`hydrate.stamp_live_elapsed`](pulse/tui/hydrate.py)), porque
  os `phase.begin` reaplicados marcariam "agora" como início de cada step.

Rodam **N runs ao mesmo tempo**. Daí o id da run ser único: `RunState.id` é o
mesmo `runs.id` do SQLite (o daemon batiza a run e passa o id ao motor em
`run_workflow(run_id=…)`). Antes eram dois ids diferentes, e "reabrir a run X"
só podia ser o chute "a mais recente deste workspace".

**Parar** (`s` no cockpit) é o único que mexe na run. Ele corta o turno em voo
(`session/cancel`), devolve o step em curso para `pending` — não terminou, logo
não é `done` nem `failed` — e encerra a run com exit code `RUN_STOPPED` (130),
que não é falha: o cockpit oferece retomar na hora.

Não existe pausa. Segurar a run viva esperando o usuário custava thread e sessão
ACP abertas por tempo indefinido e dava no mesmo: a sessão ACP não congela no
meio de um turno, então o step cortado é refeito do começo de qualquer jeito.

Retomar = rodar o primeiro step que não está `done`/`skipped` — `blocked` fica
de fora desse par de propósito: retomar uma run bloqueada refaz o step que
travou, e só ele. É a única porta
de volta a uma run: não existe "refazer do zero", porque rodar tudo de novo é
começar uma run nova — assim a tentativa anterior fica no histórico em vez de ser
sobrescrita.

O `run_id` é o mesmo, então o cockpit reabre com o passado da run:
[`hydrate.restore_run`](pulse/tui/hydrate.py) devolve log, tools e duração de
`run_events`/`run_steps` antes de o motor recomeçar. Sem isso a tela nascia vazia
e o que já tinha fechado voltava como "concluído" e nada mais.

Run que **falhou** também é retomável, e é o caso em que mais se quer voltar: o
que já fechou está em `run_steps`, então retomar roda só o que faltou. Quem
decide é o step, não o status da run — por isso um step que não fecha é gravado
como `failed` na hora, e nunca fica `running` no banco depois que a run acabou.

Contrato completo: [`pulse/domain/control.py`](pulse/domain/control.py).

### Esperar o usuário não é pausar a run — mas também não é trabalho do agente

Quando o agente pede algo a quem está na frente da tela (permissão de tool,
questionário, aprovação de step, menu de retry ou de bloqueio), a run não pausa:
ela continua viva, com a sessão ACP aberta, só que **parada**. Enquanto isso:

* a run é reportada com status `awaiting_input` (`/api/runs` e tabela `runs`), e
  o evento `run.awaiting` vai pelo barramento para toda tela anexada;
* o cronômetro do step congela, e o tempo esperado é somado em
  `run_steps.waiting_seconds` — a duração que a sidebar e o histórico mostram é
  sempre `ended_at - started_at - waiting_seconds` (`StepRecord.elapsed_seconds()`,
  somando as voltas de um laço). Sem esse desconto, uma
  aprovação deixada para o dia seguinte aparecia como um step de doze horas;
* a Home anuncia a sessão no painel de avisos, com a mesma lista que o
  `pulse daemon status` imprime.

O ponto único onde isso é observado é
[`WatchedPrompts`](pulse/acp/watched_prompts.py), o proxy que embrulha o
`PromptPort`: toda pergunta — do ACP ou do motor — passa por ele, então não há
caminho de pergunta que escape da contagem. O runner não grava nada: avisa a
porta `UserWaitListener` ([`pulse/domain/ports.py`](pulse/domain/ports.py)), e o motor liga a
ela o [`RunWaits`](pulse/orchestrator/waits.py), que aplica a intenção no
agregado (`run.await_input()` e `run.end_wait(step_id, segundos)`) e salva a
run inteira. Uma run que terminou com a pergunta aberta (parar) mantém o fim que
teve — fechar a pergunta não a devolve a `running`.

**O que a política resolve não é pergunta.** `auto_approve`, `deny_writes` e o
veto a terminal são regra, e regra o Pulse aplica onde a run roda:
[`decide_permission`](pulse/replies/permission.py) devolve a resposta e só cai
no `None` — que é o que vira pergunta de verdade — quando a política é `ask`,
ou em `deny_writes` quando o kind não diz se escreve (`execute`, desconhecido).
Enquanto essa decisão morava só na TUI, uma run com o cockpit fechado parava
para sempre num `edit`: o daemon publicava a pergunta, não havia tela para
respondê-la, e a run ficava "precisando de você" para algo que já estava
decidido. Quem fecha a tela não pode travar a run; quem decide por política não
pode acordar ninguém.

### Onde a run trabalha

Por padrão, onde sempre trabalhou: a raiz do projeto. Quem liga **"Worktree"**
nas configurações do projeto (`project_settings.use_worktree`, e a opção só
aparece se o root for repositório git) passa a ter **uma run, um worktree**:

```
~/.pulse/worktrees/<slug com / trocado por ->        branch confirmada (slug da tarefa)
```

A pasta deriva da branch (`worktree_folders` em `pulse/domain/branch_name.py`):
`feat/fix-login` abre `~/.pulse/worktrees/feat-fix-login` na branch
`feat/fix-login`. Duas branches que caem na mesma pasta (`feat/x` e `feat-x`)
não colidem: a segunda ganha o id curto da run como sufixo.

O que isso resolve é a mistura: duas runs simultâneas escreviam na mesma árvore
de trabalho, e qualquer run misturava a entrega do agente com o que a pessoa
estava editando no editor. Com o worktree, revisar a entrega de uma run é um
`git diff` de uma branch, e descartá-la é apagar um diretório.

Dois caminhos saem daqui, e confundi-los quebra coisas diferentes:

| Valor | É | Quem usa |
|---|---|---|
| `runs.workspace_root` | A **raiz do projeto** | histórico, `resolve_config`, `find_resumable` |
| `runs.worktree_path` | Onde o **agente** escreveu | `AcpSessionRunner(cwd=…)`, `{{workspace}}`, painel de artefatos |

`workspace_root` continua sendo a raiz mesmo com worktree porque é por ele que
o histórico casa a run ([`HistoryCatalog`](pulse/history/catalog.py)); gravar o
worktree ali sumiria com a run da lista do projeto. E a config é resolvida pela
raiz porque `load_project_config` procura o root registrado em `projects` — um
worktree não está lá, e resolver por ele faria as settings por agente sumirem
sem erro nenhum.

Quem decide é [`prepare_workspace`](pulse/orchestrator/worktree.py), pela porta
`Workspace` (o adapter de produção é [`GitWorkspace`](pulse/vcs/workspace.py)), em três
casos: run retomada **reusa** o worktree que já tem (abrir um segundo jogaria
fora o que os steps anteriores produziram); sem isolamento, roda na raiz; com
isolamento, `git worktree add` na branch que a pessoa confirmou antes de
começar (o slug do formulário da run, que acompanha o título até ser editado;
nome ocupado é recusado ali mesmo). Falhar ao abrir o
worktree **para a run** — rodar na árvore de trabalho da pessoa é justamente o
que a chave pediu para não acontecer.

Projeto numa subpasta do repositório (`repo/service`): o worktree é do
repositório inteiro, mas a run trabalha em `<worktree>/service`, o mesmo lugar
relativo de quando roda sem worktree. É esse caminho que vai para
`runs.worktree_path`, e por isso `cwd`, `{{workspace}}`, menções `@arquivo` e
caminhos de artefato apontam para o mesmo arquivo nos dois modos. Se a subpasta
ainda não está commitada, é criada vazia no worktree. O Autocommit só enxerga
o que mudou dentro dela, e remover o worktree remove a raiz dele.

Três opções de projeto, todas desligadas por padrão: **Worktree**,
**Autocommit** (`atomic_commits`) e **PR/MR** (`auto_pull_request`, só com as
duas). Worktree e Autocommit são independentes. Autocommit grava um commit por
step com `workflow_steps.commit_type` (`feat` ou `fix`; vazio não commita), só
com os caminhos que mudaram naquele step (arquivos de pasta não rastreada
contam um a um): dentro do worktree, na branch da run; sem worktree, na raiz do
projeto e na branch atual dele (fora de um repositório ou com HEAD destacado,
não commita). O commit grava só esses caminhos (`git commit -- <caminhos>`): o
que o usuário já tinha no stage fica fora e continua no stage. Na raiz, um
arquivo que o usuário salva no editor enquanto o step roda também conta como
mudança do step e entra no commit; só o worktree isola as duas coisas. No fim
da run, com Autocommit ligado e se a run commitou desde que começou
(`runs.branch_base`), o Pulse faz `git push -u origin` da branch: a da run, com
worktree, ou a atual do projeto, na raiz. Na raiz, o checkout e a branch ficam
como estão. Sem Autocommit nada é publicado, mesmo que o agente tenha
commitado sozinho. Com PR/MR ligado, abre o
pedido **em draft** no GitHub (`gh pr create --draft`) ou no GitLab
(`glab mr create --draft`) contra o `origin/HEAD` (sem ele, o pedido não abre e
a run avisa). O corpo segue o template do repositório na branch default
(`.github/pull_request_template.md` e os caminhos irmãos no GitHub, ou
`.gitlab/merge_request_templates/Default.md`, sem diferenciar maiúsculas, no
GitLab); sem arquivo, usa `workflow_defs.pull_request_template`, e com a coluna
vazia o corpo é o pedido seguido dos commits. Um turno do agente preenche as
seções que o pedido, os commits e os resumos dos steps sustentam; se a sessão
falha, a run avisa e o draft abre com o template. Parar a run durante esse
turno não abre o draft: a run termina parada e o worktree fica para retomar. O
título segue Conventional Commits: o título da run quando já está nesse
formato, senão o assunto do commit mais antigo que estiver, senão o título da
run ou a branch. Um step com
`opens_request` abre esse draft assim que a última unidade dele termina — na
semente, a última task de `implement` em `new-issue` — e o worktree continua
para os steps seguintes. O fim da run faz push de novo, para os commits
posteriores entrarem no mesmo draft, e não abre um segundo pedido. Workflow sem
esse step abre o draft só no fim. Push recusado no meio da run só avisa; push
recusado no fim encerra a run. Push ok e árvore limpa: a pasta do worktree sai e a branch local sai com
`git branch -d`; fica a branch remota. Push recusado, árvore suja, run parada
ou step falho: a pasta e a branch local ficam. O motor fala com git, `gh` e
`glab` pela porta `Workspace`.

As três opções do projeto são só o **ponto de partida**. Por padrão a tarefa é
só uma descrição, que vai como `prompt` e segue o projeto; o formulário completo
(título, slug, descrição e as três chaves, aberto em *Mais opções*) começa com elas e o que a pessoa
marcar vale **só para aquela run**: vai no `POST …/runs` como `git` (`ENGINE_PROTOCOL` 11), e o projeto
não muda. A run grava título, descrição e as opções em `runs` ao nascer
([`GitOptions`](pulse/domain/git_options.py), sempre em escada: ligar PR/MR liga
as anteriores, desligar Worktree desliga as seguintes), e uma run retomada usa
as **suas** opções, não as que o projeto tiver depois. Run gravada antes disso
tem as colunas nulas e segue o projeto, como seguia. O título dá nome à run no
histórico; o prompt que os agentes leem é título e descrição juntos
([`TaskBrief`](pulse/domain/task_brief.py)), em `{{user_prompt}}`.

A branch é lida nos três casos, inclusive sem worktree, e é isso que faz a
sessão mostrar `modelo · branch` na linha de meta do stream. Ela chega à tela
pelo evento `run.context` (cwd + branch), publicado antes do primeiro step:
como vai pelo barramento, o replay o entrega a quem anexa depois, e o painel de
artefatos reaponta sozinho para o diretório certo.

**O worktree não é limpo sozinho.** Ele é a entrega — o código está lá, na
branch onde foi escrito. Sai pelo detalhe do histórico (`w`), ou junto quando a
run é apagada, e em nenhum dos dois com `--force`: worktree com mudança não
commitada é mantido, porque quem apaga uma linha do histórico não está pedindo
para jogar trabalho fora. A branch sempre fica. Enquanto o daemon executa a
run, nem o `w` nem apagar a run removem nada (409): o agente trabalha ali, e é
o daemon quem salva o agregado. Quem decide é a memória do daemon, não o status
gravado, então uma run que ficou `running` depois de um crash continua
apagável (`ENGINE_PROTOCOL` 9). O histórico só limpa a coluna do caminho (`run_store.clear_worktree`),
nunca grava a run inteira por cima do que o daemon acabou de salvar.

O git falado aqui é o CLI por `subprocess`, em [`pulse/vcs/`](pulse/vcs/).
Leitura nunca levanta (sem git no PATH, a sessão só fica sem branch); só
`worktree add` e `worktree remove` levantam.

### Valores disponíveis no `prompt_template`

`{{chave}}`, e `{{#if chave}}…{{/if}}` para trecho opcional
([`pulse/orchestrator/render.py`](pulse/orchestrator/render.py)). Chave sem valor é
**erro**, não buraco — instrução truncada sairia silenciosa e ninguém notaria até
a run sair errada.

| Chave | Conteúdo |
|-------|----------|
| `user_prompt` | o que o usuário pediu |
| `workspace` | diretório onde o agente trabalha (o worktree, quando há um) |
| `workflow_id` / `run_id` / `step_id` / `step_label` | identidade do passo |
| `previous_summary` | resposta do último step que produziu resumo |
| `previous_status` | como aquele step fechou: `done` ou `skipped` |
| `artifacts` | arquivos que a run já escreveu, um por linha |

Note o que **não** existe: nenhuma chave com nome de artefato ou de fase. O motor
não tem nenhum para oferecer.

---

## 3. Camadas (de fora para dentro)

### 3.1 Entrada — CLI

| Arquivo | Função |
|---------|--------|
| [`pulse/cli/main.py`](pulse/cli/main.py) | Lê o comando (`init`, `doctor`, `config`, `daemon`) ou abre a TUI |
| [`pulse/cli/daemon_command.py`](pulse/cli/daemon_command.py) | `pulse daemon start \| stop \| status` |
| [`pulse/__main__.py`](pulse/__main__.py) | Permite `python -m pulse` |

Entry points: `pulse` → CLI, `pulse-engine` → daemon em foreground,
`pulse-mcp-ask` → servidor MCP de perguntas.

### 3.2 Interface — TUI Textual

Só tela e interação. Não executa workflow no próprio processo.

| Caminho | Função |
|---------|--------|
| [`pulse/tui/app.py`](pulse/tui/app.py) | App Textual; abre home, cockpit, settings, onboarding, history |
| [`pulse/tui/engine.py`](pulse/tui/engine.py) | O daemon visto pelas telas: leituras e escritas tipadas sobre `/api/*`; daemon fora do ar vira `EngineUnavailable`, erro respondido pelo daemon vira `EngineRefused` (base comum `EngineError`) |
| [`pulse/tui/screens/home.py`](pulse/tui/screens/home.py) | Menu; em "Nova sessão" troca o banner pelo seletor de workflows no estilo das CLIs de agentes (breadcrumb, etapas em coluna, cadeia de etapas do item apontado) e abre o formulário da tarefa no mesmo layout; `@` na descrição lista os arquivos do projeto (`/api/workspace/files`, via [`file_mention.py`](pulse/tui/widgets/file_mention.py)) e insere o caminho escolhido como texto; com worktree, só os rastreados, pois o run parte de um commit e um arquivo novo não estaria lá |
| [`pulse/tui/screens/cockpit.py`](pulse/tui/screens/cockpit.py) | Run ao vivo (steps, log, prompts, artefatos) |
| [`pulse/tui/screens/settings.py`](pulse/tui/screens/settings.py) | Runtime, modelo, permissões por agente; doctor — lidos e gravados por `/api/settings`; o menu segue o `/config` das CLIs de agentes (breadcrumb, `❯` no item, valor em coluna, `✓` na escolha atual, espaço alterna, Esc volta à linha de origem) |
| [`pulse/tui/menu_rows.py`](pulse/tui/menu_rows.py) | Como um item de menu se desenha: `❯`, rótulo, valor alinhado, descrição, `✓` na escolha atual, e o breadcrumb — função pura dos dados |
| [`pulse/tui/widgets/menu_list.py`](pulse/tui/widgets/menu_list.py) | `MenuList`: a lista de itens com o `❯` que acompanha o cursor e volta ao item de origem; usada nas configurações e na nova sessão |
| [`pulse/tui/settings_rows.py`](pulse/tui/settings_rows.py) | O que só as configurações mostram: estado dos toggles, tom do feedback e linhas do doctor |
| [`pulse/tui/key_hints.py`](pulse/tui/key_hints.py) | A linha de atalhos no rodapé dos seletores (histórico, configurações, nova sessão) |
| [`pulse/tui/screens/onboarding.py`](pulse/tui/screens/onboarding.py) | Assistente da primeira execução: checks, login, workspace e sonda ACP, via `/api/setup` e `/api/runtimes` |
| [`pulse/tui/screens/history*.py`](pulse/tui/screens/) | Runs passadas e detalhe; a lista segue o seletor de sessões das CLIs de agentes (busca que dirige a lista, `❯` no item, Esc recua um nível) |
| [`pulse/tui/history_rows.py`](pulse/tui/history_rows.py) | Como uma run vira item da lista: título e linha de fatos (workflow, status, idade, duração líquida, etapas, branch) — função pura do item e do relógio |
| [`pulse/tui/state.py`](pulse/tui/state.py) | `CockpitState` — estado visual, só memória |
| [`pulse/tui/artifact_tab.py`](pulse/tui/artifact_tab.py) | A aba de artefatos do cockpit: lista, seleção e painel (mixin de `CockpitState`) |
| [`pulse/tui/strings.py`](pulse/tui/strings.py) | Todo texto visível da TUI, em português, num só módulo |
| [`pulse/tui/adapters/cockpit_sink.py`](pulse/tui/adapters/cockpit_sink.py) | Eventos do Engine → atualiza a tela |
| [`pulse/tui/adapters/prompt_bridge.py`](pulse/tui/adapters/prompt_bridge.py) | Perguntas/aprovações na TUI |
| [`pulse/tui/hydrate.py`](pulse/tui/hydrate.py) | Reconstrói a tela a partir do `RunLog` de uma run gravada (`GET /api/runs/{id}/log`) |
| [`pulse/tui/brand.py`](pulse/tui/brand.py) | Banner e linha de pulso da home e da CLI |

A sidebar é montada por `configure_workflow(id, label=…, steps=…)` com a forma
que `/api/workflows` serve — a mesma definição que o motor lê. Não há mapa de
fases na UI.

O login do runtime (`agent login`, `claude /login`) é o único processo que o
lado cliente abre ([`client/runtime_login.py`](pulse/client/runtime_login.py)):
é interativo e precisa do terminal do usuário, que o daemon destacado não tem.
O argv vem do registro de runtimes do daemon, nunca de texto digitado.

### 3.3 Cliente do Engine

| Arquivo | Função |
|---------|--------|
| [`pulse/client/engine_client.py`](pulse/client/engine_client.py) | Cliente HTTP (só o UDS; TCP apenas com `over_tcp=True`, para tooling); pode auto-iniciar o daemon |
| [`pulse/client/run_session.py`](pulse/client/run_session.py) | Cria (ou **anexa**) → escuta SSE → responde `prompt.request` → devolve exit code |
| [`pulse/client/active_runs.py`](pulse/client/active_runs.py) | O que está rodando agora, para o Histórico oferecer voltar |
| [`pulse/client/daemon_process.py`](pulse/client/daemon_process.py) | O processo do daemon visto de fora: está vivo? parar — pelo arquivo de meta, sem importar o servidor |
| [`pulse/client/protocol.py`](pulse/client/protocol.py) | `ENGINE_PROTOCOL` e os eventos de controle do stream; módulo neutro que cliente e daemon leem |
| [`pulse/client/runtime_login.py`](pulse/client/runtime_login.py) | Roda o login do runtime no terminal do usuário |

### 3.4 Engine — daemon (composition root)

| Arquivo | Função |
|---------|--------|
| [`pulse/daemon/server.py`](pulse/daemon/server.py) | Sobe Uvicorn em TCP + UDS (socket `0600` desde o `bind`); recusa `--host` fora de `127.0.0.1`/`localhost`; ancora o cwd em `~/.pulse`; no SIGTERM para as runs antes de sair (`GracefulServer`) |
| [`pulse/daemon/runs.py`](pulse/daemon/runs.py) | `RunManager`: uma thread por run (N simultâneas); listar, cancelar, podar as encerradas, parar todas no desligamento (`shutdown`). `run_engine` monta as portas do motor |
| [`pulse/daemon/events.py`](pulse/daemon/events.py) | Barramento de eventos + correlator de prompts |
| [`pulse/daemon/logs.py`](pulse/daemon/logs.py) | Log operacional do daemon: uma linha por fato da run, com `run_id` ([docs/logs.md](docs/logs.md)) |
| [`pulse/daemon/adapters.py`](pulse/daemon/adapters.py) | `StreamSink`/`PromptPort` do domínio → eventos SSE |
| [`pulse/api/app.py`](pulse/api/app.py) | Monta o app FastAPI: hosts confiáveis, guarda de navegador, handler de erro (traceback no log do daemon) e os routers abaixo |
| [`pulse/api/browser_guard.py`](pulse/api/browser_guard.py) | Recusa (`403`) request com `Origin` e endurece os headers de toda resposta ([ADR 0003](docs/adr/0003-listeners-locais-recusam-navegador.md)) |
| [`pulse/api/token_guard.py`](pulse/api/token_guard.py) | Só no listener TCP: recusa (`401`) request sem o token do daemon ([ADR 0005](docs/adr/0005-tcp-exige-token-do-daemon.md)) |
| [`pulse/api/system_routes.py`](pulse/api/system_routes.py), [`config_routes.py`](pulse/api/config_routes.py), [`settings_routes.py`](pulse/api/settings_routes.py), [`run_routes.py`](pulse/api/run_routes.py), [`history_routes.py`](pulse/api/history_routes.py) | Rotas por recurso: status/doctor, config, setup/runtimes/models/settings/arquivos do workspace, workflows/runs/prompts, histórico e log gravado da run; `deps.py` entrega o `RunManager` |

**Desligamento.** No primeiro SIGTERM/SIGINT o daemon para cada run ativa pelo
mesmo caminho do cancelamento — a run grava `RUN_STOPPED`, o step volta a
pendente (retomável) e o motor fecha a sessão, o que encerra o processo ACP — e
espera até `SHUTDOWN_GRACE_SECONDS` (`domain/control.py`), numa thread própria: o
sinal cai na thread do event loop, que pode estar segurando o lock que a parada
precisa. Runs novas recebem
`503` a partir daí. Só então o Uvicorn sai: o shutdown dele espera as conexões
abertas, e o stream SSE de um cliente anexado só termina quando o barramento da
run fecha. Run que não parou no prazo vai para o log do daemon pelo id; um
segundo sinal força a saída. `pulse daemon stop` espera esse prazo e mais um
pouco.

O daemon **não** usa o diretório de quem o iniciou. Ele sobe destacado e ficaria
meses com esse cwd herdado; apagar o projeto de origem o deixaria parado numa
pasta da Lixeira, onde o macOS nega até `getcwd()` — e toda run nova morria aí,
antes do primeiro step. Por isso `run_daemon` faz `chdir` para `~/.pulse`, e
quem ainda precisa perguntar "onde estamos?" usa
[`safe_cwd`](pulse/store/paths.py), que cai no mesmo diretório em vez de
levantar. Nada se perde: a run sempre roda com `cwd` explícito — o workspace que
o cliente mandou, ou o worktree dela.

Os dois transportes atendem só clientes locais que não são navegador: request
com `Origin` recebe `403` e `Host` precisa ser local. Um POST `no-cors` de uma
página não tem preflight — CORS só esconderia a resposta, a rota rodaria. O
bridge MCP `AskQuestion` segue a mesma regra
([ADR 0003](docs/adr/0003-listeners-locais-recusam-navegador.md)).

Loopback não separa usuários do SO. O socket é `0600`; o TCP cobra
`Authorization: Bearer <token>`, um token gerado a cada início do daemon e
gravado em `~/.pulse/daemon.json` (`0600`). Sem ele, `401` antes de qualquer
rota. O cliente só manda o token por TCP
([ADR 0005](docs/adr/0005-tcp-exige-token-do-daemon.md)).

#### API (`/api`)

| Recurso | Rotas |
|---------|-------|
| Runtime | `GET /status`, `GET /doctor`, `POST /doctor/acp-probe` |
| Config | `GET /config`, `GET /config/resolved`, `PATCH /config/global`, `POST /config/project` |
| Workflows | `GET /workflows` (do banco, com os steps), `POST /workflows/{id}/runs` |
| Runs | `GET /runs` (o que está vivo), `GET /runs/{id}`, `POST /runs/{id}/cancel`, `GET /runs/{id}/events?after=N` (SSE) |
| Prompts | Engine emite `prompt.request` no SSE; cliente responde `POST /prompts/{id}/answer` |
| History | `GET /history`, `GET`/`DELETE /history/{id}`, `GET`/`DELETE /history/{id}/worktree`, `GET /runs/{id}/log` |
| Setup e settings | `GET /setup`, `POST /setup/onboarding`, `GET /runtimes`, `GET /runtimes/{id}/checks`, `GET /models`, `GET /settings`, `PATCH /settings/defaults`, `PATCH /settings/agents/{id}`, `PUT /settings/worktree` |

#### Eventos no SSE

`run.started` · `run.stopped` ·
`run.cancel_requested` · `run.finished` · `run.context` · `phase.begin` ·
`phase.info` · `phase.error` · `phases.sync` · `session.update` · `session.id` ·
`session.model` ·
`stream.finish` · `stream.finish_question` · `prompt.request` · `prompt.answered` ·
`stream.replay_end` · `stream.ping`

`phase.begin` traz o `title` do step e o `turn` (1 no primeiro turno, 2 em
diante quando o step continua na mesma sessão); `session.model` traz o `model`
com o nome que o agente dá a ele. São campos, não texto montado: a tela compõe
"— continuação (n)" e o cabeçalho do modelo com as próprias palavras, sem ler de
volta um título em português (`ENGINE_PROTOCOL` 7).

`run.context` abre a run dizendo onde ela trabalha e em que branch (ver §Onde a
run trabalha). Vem antes de qualquer `phase.begin` de propósito: é por ele que o
painel de artefatos sabe em que pasta procurar arquivo.

`session.update` leva o `session/update` do agente cru; quem interpreta é o
cockpit. Além do texto e das tools, ele lê o `used` do `usage_update` como
`ContextUsage` (`history/events.py`): quantos tokens o contexto do step ocupa
agora. A barra lateral mostra `42k tokens` ao lado do tempo de cada step e o
cabeçalho, a soma da última leitura de cada step. Como o
`session.update` é reenviado no replay, voltar à run reconstrói os números. O
`RecordedSessionLog` grava a última leitura de cada step em
`run_steps.context_tokens`, e o histórico reabre a run com ela; o `save` do
motor não escreve essa coluna, para não apagar uma leitura mais nova; só a zera
quando o step volta a `pending`, porque ele roda de novo em outra sessão. Runtime
que não emite `usage_update` não mostra o indicador.

Os dois últimos são do transporte, não da run: `stream.replay_end` marca onde o
passado reenviado acaba (ver §Sair, voltar e parar) e `stream.ping` é o
batimento do stream ocioso, que dá ao cliente um ponto de retorno regular para
largar o stream sem a run precisar emitir nada.

### 3.5 Domínio

`domain/` e `replies/` não importam nenhum outro pacote do Pulse: são valores,
regras e parsers sem I/O. `orchestrator/` usa os dois para executar a run. A
TUI lê valores do domínio, mas **não** chama o orquestrador para executar.
Quem usa um tipo do domínio importa de `pulse.domain`, nunca de um módulo que
o reexporta (`tests/architecture/test_domain_imports.py`), e o `mypy` checa
`domain/` e `orchestrator/` como `--strict`, sem nenhum `Any` no código
(`tests/architecture/test_domain_typing.py`). O motor não importa `acp/`,
`store/`, `vcs/` nem `doctor/`, nem por tabela: o que ele faz no mundo passa
pelas portas ([ADR 0002](docs/adr/0002-engine-depends-on-ports.md)). O porquê dessa divisão está na
[ADR 0001](docs/adr/0001-camada-de-dominio.md).

| Arquivo | Função |
|---------|--------|
| [`pulse/domain/run.py`](pulse/domain/run.py) | Agregado da run: `RunRecord`/`StepRecord`, status e transições com guarda, sem I/O |
| [`pulse/domain/workflow.py`](pulse/domain/workflow.py) | `WorkflowDef`, `StepDef`, `AgentDef` — a definição como value object, com os laços (`loops()`, `RepeatRule`, `Loop.next_round`), o protocolo de desfecho e os filhos de fan-out |
| [`pulse/domain/outcome.py`](pulse/domain/outcome.py) | O bloco `pulse:outcome` e o seu parser estrito |
| [`pulse/domain/control.py`](pulse/domain/control.py) | Parar uma run, seguro entre threads; exit codes da run |
| [`pulse/domain/ports.py`](pulse/domain/ports.py) | As portas do motor — `StreamSink`, `PromptPort`, `RunRepository`, `AgentSession`, `AgentProfiles`, `Workspace` — e as implementações Null |
| [`pulse/replies/`](pulse/replies/) | Parse das respostas: aprovação, permissão, questionário; [`acp_payloads.py`](pulse/replies/acp_payloads.py) converte o JSON do agente em value objects tipados na fronteira (`mypy --strict`, sem `Any`) |
| [`pulse/orchestrator/engine.py`](pulse/orchestrator/engine.py) | `run_workflow` — o laço de steps, retry e parada, sobre `EnginePorts` |
| [`pulse/orchestrator/wiring.py`](pulse/orchestrator/wiring.py) | `EnginePorts` e o que todo step de uma run compartilha |
| [`pulse/orchestrator/menus.py`](pulse/orchestrator/menus.py) | O que a pessoa decide quando um step não fecha: refazer, orientar, pular ou parar |
| [`pulse/orchestrator/worktree.py`](pulse/orchestrator/worktree.py) | Onde a run trabalha: raiz ou worktree próprio |
| [`pulse/orchestrator/loops.py`](pulse/orchestrator/loops.py), [`fanout.py`](pulse/orchestrator/fanout.py) | Aplica na run a rodada ou o fim do laço, e expande o fan-out de itens |
| [`pulse/orchestrator/agent_text.py`](pulse/orchestrator/agent_text.py) | Os textos que o próprio Pulse escreve, inclusive o do corpo do PR/MR |
| [`pulse/orchestrator/render.py`](pulse/orchestrator/render.py) | Engine `{{placeholder}}` |
| [`pulse/orchestrator/wording.py`](pulse/orchestrator/wording.py) | O que o motor diz ao usuário: avisos da run, menu de step, motivo de não concluir ([ADR 0004](docs/adr/0004-texto-de-tela-mora-com-quem-o-compoe.md)) |

### 3.6 ACP e runtimes

| Arquivo | Função |
|---------|--------|
| [`pulse/acp/session_runner.py`](pulse/acp/session_runner.py) | Adapter de `AgentSession`: processo do agente, JSON-RPC, sessões, prompts. Recebe do daemon, por porta, o dialeto do runtime (`RuntimeDialect`), a ponte de perguntas (`QuestionChannel`) e o log da run (`SessionLog`) |
| [`pulse/acp/step_turns.py`](pulse/acp/step_turns.py) | Os turnos de um step na sua sessão: questionário de aprovação e continuações |
| [`pulse/acp/reply_clock.py`](pulse/acp/reply_clock.py) | Prazo de resposta de cada request: silêncio em `session/prompt`, fixo nos demais |
| [`pulse/acp/watched_prompts.py`](pulse/acp/watched_prompts.py) | Proxy do `PromptPort`: aplica a política de permissão e mede a espera do usuário |
| [`pulse/acp/client.py`](pulse/acp/client.py) | Cliente ACP + probe de conexão |
| [`pulse/runtimes/`](pulse/runtimes/) | `AgentRuntime` + backends `cursor`, `claude` e `codex` (via `@agentclientprotocol/codex-acp`); cada um é um `RuntimeDialect` |
| [`pulse/replies/session_models.py`](pulse/replies/session_models.py) | O catálogo de modelos da resposta ao `session/new` (ACP puro e o dialeto do Claude), lido igual pelo runner e pelos runtimes |
| [`pulse/mcp/channel.py`](pulse/mcp/channel.py) | `McpQuestionChannel`: a ponte MCP `AskQuestion` como `QuestionChannel` |
| [`pulse/history/session_log.py`](pulse/history/session_log.py) | `RecordedSessionLog`: o `SessionLog` que grava `run_events`, `run_artifacts` e o ponteiro de sessão |

Os adapters não se importam entre si: `acp/` conhece só as portas, e quem liga
runtime, ponte MCP e log a cada run é `daemon/runs.py`. O contrato "Adapters
depend on the domain, not on each other" vale também para cadeias indiretas e
não tem exceção.

Adicionar um agente novo é escrever um módulo com a subclasse de `AgentRuntime` e
registrá-lo em `RUNTIMES`. Config, doctor, onboarding e session runner passam a
enxergá-lo sem mudanças.

### 3.7 Store, config, history

| Pasta | Função |
|-------|--------|
| [`pulse/store/workflow_defs.py`](pulse/store/workflow_defs.py) | Persistência das definições de workflow, step e agente |
| [`pulse/store/runs.py`](pulse/store/runs.py) | Persistência da run, log e artefatos; `SqliteRunRepository` é o adapter de `RunRepository` |
| [`pulse/store/paths.py`](pulse/store/paths.py) | O layout de `~/.pulse`, definido num lugar só |
| [`pulse/store/db.py`](pulse/store/db.py) | Schema + disparo da semente |
| [`pulse/store/factory/`](pulse/store/factory/) | Semente: os loops e playbooks de fábrica, lidos uma vez |
| [`pulse/config/`](pulse/config/) | Config global e por projeto, resolve efetivo, catálogo de models; `ConfiguredAgentProfiles` é o adapter de `AgentProfiles` |
| [`pulse/config/project_settings.py`](pulse/config/project_settings.py) | O que a tela de settings mostra e grava: valor efetivo (agente → projeto → máquina → padrão) e as escritas |
| [`pulse/config/onboarding.py`](pulse/config/onboarding.py) | Onde a primeira execução está e o que concluir o assistente grava |
| [`pulse/history/`](pulse/history/) | Runs passadas, lidas de `runs`/`run_steps` (no daemon); `HistoryItem` com o codec que cliente e daemon usam |
| [`pulse/history/run_log.py`](pulse/history/run_log.py) | `RunLog`: a run gravada como o cockpit a reconstrói — tempos dos steps, log e artefatos — com o codec do fio |
| [`pulse/history/status_labels.py`](pulse/history/status_labels.py) | Rótulo, cor e ícone de cada status: os mesmos na tela e na busca do histórico |
| [`pulse/history/log_wording.py`](pulse/history/log_wording.py) | As palavras do log da run (bolhas do diálogo, marcador de continuação), gravadas e redesenhadas iguais |
| [`pulse/history/run_lines.py`](pulse/history/run_lines.py) | A linha de uma run viva, igual na Home e em `pulse daemon status` |
| [`pulse/doctor/`](pulse/doctor/) | Checks de binário/auth/ambiente |
| [`pulse/mcp/`](pulse/mcp/) | Ponte MCP AskQuestion |
| [`pulse/vcs/`](pulse/vcs/) | O git que o Pulse fala: branch atual e worktree por run; `GitWorkspace` é o adapter de `Workspace` |

---

## 4. Como um agente é resolvido

Duas cascatas diferentes, e é fácil confundi-las.

**Por workflow** (qual backend a run usa por padrão):

```
projeto.workflows[id] → global.workflows[id] → projeto.defaults
                     → global.defaults → defaults do código
```

**Por agente de step** (quem roda *este* step):

```
agent_defs[step.agent_id]       runtime/model/policy declarados
  → agent_settings              o que o usuário ajustou na TUI (por projeto)
  → cascata de defaults acima
  → fallback de disponibilidade  runtime declarado não instalado nesta máquina
```

Campo vazio em `agent_defs` significa "use o padrão da máquina". Gravar um
runtime concreto na semente congelaria a escolha feita no `pulse init`.

`machine_workflows` e `project_workflows` guardam **override de agent/model por
id de workflow** — não definem pipeline, e nascem vazios.

Código: [`pulse/config/resolved.py`](pulse/config/resolved.py).

---

## 5. Artefatos

O Pulse **não gera arquivo nenhum**. O agente escreve onde o `prompt_template` do
step mandar.

A descoberta é pelos **tool-calls do ACP**: um `write`/`edit`/`create` faz o
log da sessão gravar o caminho em `run_artifacts`
([`RecordedSessionLog`](pulse/history/session_log.py)). O caminho vem de
`locations[].path` ou do `rawInput` — cada runtime reporta de um jeito.

Consequência: não há convenção de pasta nem de nome, e `run_artifacts` grava
toda escrita — `src/main.rs` inclusive, porque `{{artifacts}}` e o bloco de
retry listam o que o step escreveu. Só o **painel** filtra: mostra apenas `.md`
dentro do worktree (`is_displayable_artifact` em
[`pulse/tui/artifacts.py`](pulse/tui/artifacts.py)), para que um rascunho em
`/tmp` ou um arquivo de código não tome o lugar do documento da rodada.

Cada linha é chaveada por `(run_id, path, step_id)`: um step de correção que só
edita o arquivo de outro step também o tem como artefato. Escrever de novo
atualiza `created_at`, então a rodada 2 de um loop que reescreve o mesmo arquivo
o põe como o mais recente — é o que o painel seleciona.

O caminho é gravado **relativo ao diretório onde a run trabalhou**, que com
isolamento é o worktree dela (§Onde a run trabalha). Por isso o painel precisa
do `run.context`: é ele que diz a raiz sobre a qual esses caminhos se abrem.

---

## 6. Fluxo completo (uma run na TUI)

```
 1. Usuário: pulse
 2. cli/main.py garante o Engine up → abre PulseApp (HomeScreen)
 3. Home lista os workflows (GET /api/workflows); usuário escolhe e descreve a tarefa
 4. CockpitScreen monta a sidebar com a forma servida pelo daemon → EngineRunSession
 5. client: POST /api/workflows/{id}/runs
 6. daemon/runs.py abre uma thread → orchestrator/engine.py
 7. Cria a run (`runs` + `run_steps`) e entra no laço de steps
 8. Por step: resolve o agente, renderiza o prompt, abre sessão ACP isolada
 9. Agente responde → session/update → SSE → CockpitSink → tela;
    write/edit → run_artifacts; tudo → run_events
10. Agente pergunta → prompt.request → dock na TUI → POST /prompts/{id}/answer
11. Fim do turno → questionário de aprovação → step vira `done` → próximo step
12. run.finished → o que permanece são os arquivos que o agente escreveu
```

Em qualquer ponto de 8 a 11 o usuário pode sair (`q`): a run segue no daemon e o
Histórico a mostra no topo, como `executando`. Entrar de volta refaz os passos 9
a 11 desde o começo da run, reenviados pelo barramento — a tela volta como
estava, e só então o vivo continua.

Reabrir uma run **encerrada** pelo histórico usa as mesmas tabelas: `run_steps` dá a sidebar,
`run_events` dá o stream, `run_artifacts` dá o painel — sem ler o store do
runtime nem varrer pasta.

O que vai para `run_events` é o **mesmo rótulo** que a tela ao vivo mostra:
`history/session_log.py` acumula os updates de cada tool-call e passa por
`history/tool_detail.build_tool_labels` antes de gravar, então o tipo (`Read`,
`Shell`, `Write`…), o alvo e o detalhe são os da sessão viva — e o caminho do
artefato é gravado relativo ao workspace, que é como o painel o abre.

O **diálogo** segue junto: toda pergunta feita à pessoa — `AskQuestion`,
questionário, aprovação de fase, permissão, menu de retry — atravessa o proxy
`WatchedPrompts` (`acp/watched_prompts.py`), e de lá vai para `run_events` como o par
`Pergunta`/`Você` que a tela desenha, com o texto montado por
`history/prompt_detail.build_prompt_qa`. Quem grava é o daemon, não a TUI: a tela
só desenha, e duas janelas anexadas na mesma run gravariam a mesma resposta duas
vezes. Permissão que a política resolve sozinha não vira linha — não foi pergunta,
ninguém a viu. E o bloco de questionário que o agente escreve em texto não entra
como fala dele: vira a linha `Questionário interativo`, como no cockpit, senão as
mesmas perguntas apareceriam duas vezes.

---

## 7. O que pode / não pode misturar

| Pode | Não deve |
|------|----------|
| TUI chamar `pulse/client/` | TUI ou `client/` importar `orchestrator/`, `acp/` ou `daemon/` |
| TUI ler os modelos puros de `history/` | TUI alcançar `store/`, `config/`, `doctor/`, `runtimes/`, `vcs/` — nem por cadeia indireta |
| `history/catalog.py` e `history/session_log.py` tocarem o banco | Outro módulo de `history/` importar `store/`, `config/` ou `vcs/` |
| Daemon montar `acp/`, `store/`, `vcs/`, `config/` como portas do motor | Motor (`orchestrator/`) importar `acp/`, `store/`, `vcs/` ou `doctor/` |
| Motor falar com o mundo pelas portas de `domain/ports.py` | Domínio importar Textual / widgets |
| Motor sequenciar steps | Motor interpretar o que o agente produziu |
| Motor ler o desfecho da aprovação | Motor esperar artefato com nome conhecido |
| Definição vir do banco | Definição vir de arquivo do pacote |
| `replies/` parsear respostas | `domain/` ou `replies/` importar outro pacote do Pulse |
| `store/db.py` carregar `store/factory/` | Qualquer outro módulo importar a semente |
| `cli/` abrir a TUI | Qualquer outro pacote importar `tui/` |

As regras de import são contratos do import-linter (`[tool.importlinter]`
no `pyproject.toml`), verificados por `lint-imports` e por
`tests/architecture/test_import_contracts.py`. Dívida anterior ao contrato fica
em `ignore_imports`, cada uma com o motivo; entrada que deixa de existir quebra
o check e um teto por contrato impede entrada nova, então a lista só diminui. A
TUI e o cliente não têm dívida: a única entrada do contrato da TUI é o layout de
`~/.pulse` (`store/paths.py`), ponto de encontro de cliente e daemon por desenho.
As seis de `history/` também são regra: as arestas do catálogo e do log de
sessão até o banco, as únicas do pacote que a TUI lê pelos modelos puros.
Os contratos que listam "todo pacote menos alguns" são conferidos contra as
pastas de `pulse/`, então um pacote novo já nasce coberto.

---

## 8. Design patterns usados

| Pattern | Onde | Para quê |
|---------|------|----------|
| Composition Root | `daemon/` | Só o daemon monta o grafo de serviços |
| Ports & Adapters | `domain/ports.py` + adapters TUI/API/ACP/SQLite/git | Domínio e motor independentes da UI e da infraestrutura |
| Facade | `orchestrator/engine.py` | Uma entrada estável: `run_workflow` |
| Data-driven pipeline | `workflow_defs`/`workflow_steps` | Trocar o pipeline é `INSERT`, não release |
| Transport parity | UDS + TCP | Mesmo contrato para CLI e clients futuros |
| Correlated request/response | `prompt.request` + `POST /prompts/{id}/answer` | Aprovações sobre HTTP/SSE |
| Event sourcing (leve) | `run_events` | Reabrir uma run sem depender do runtime |

---

## 9. Comandos úteis

```bash
uv sync                # .venv com o pacote e o grupo dev, travados em uv.lock

pulse                  # TUI
pulse init             # onboarding (tela Textual)
pulse doctor           # via Engine (use --local para checks locais, --json para scripts)
pulse config show
pulse config show --workflow default
pulse daemon start | status | stop
pulse-engine           # daemon em foreground

pytest
```

Duas invariantes que valem checar depois de mexer no pacote (o
`tests/architecture/test_factory_seed.py` as verifica no `pytest` e no CI, junto
com os contratos de import, o OpenAPI, o limite de linhas, os links da doc e
`tests/` espelhando `pulse/` — uma pasta por pacote, com os adapters juntos em
`tests/infra/`):

```bash
# arquivo não-Python só na semente de fábrica
find pulse -type f ! -name "*.py" -not -path "*__pycache__*" -not -path "pulse/store/factory/*"

# nenhum vocabulário de domínio fora da semente: o motor não conhece pipeline
grep -rniE "\bprd\b|techspec|new-issue|quick-fix|setup-project|analyze-codebase" \
  --include="*.py" pulse/ | grep -v "^pulse/store/factory/"
```

---

## Glossário

| Termo | Significado |
|-------|-------------|
| **Workflow** | Lista ordenada de steps, definida no banco |
| **Step** | Um passo: um agente, um prompt, uma sessão ACP isolada |
| **Run** | Uma execução concreta de um workflow |
| **Agente** | Linha em `agent_defs`: runtime + model + política + instruções |
| **Runtime** | O backend que executa um agente (`cursor`, `claude`, `codex`) |
| **Artefato** | Arquivo que o agente escreveu, descoberto por tool-call |
| **Worktree** | Cópia de trabalho isolada do repositório, uma por run, em branch própria |
| **Daemon** | Processo em background (o Engine) |
| **UDS** | Unix Domain Socket — arquivo local (`daemon.sock`); HTTP por cima |
| **SSE** | Server-Sent Events — stream HTTP de eventos da run |
| **ACP** | Agent Client Protocol — JSON-RPC com o agente |
| **Port** | Interface (contrato) que o domínio espera |
| **Adapter** | Implementação da port (TUI, API, Null…) |
| **Composition root** | Único lugar que "liga" todas as peças |

---

## Fora de escopo atual

- **Tela de edição de workflow** — hoje o único caminho para criar um pipeline é
  `pulse.store.workflow_defs.save_workflow()`. É a lacuna mais visível do desenho.
- **Troca de runtime entre steps** — `resolve_config(pulse_agent=…)` já devolve um
  runtime por agente, mas o `acp_command` é fixado na construção do
  `AcpSessionRunner`, em `run_engine`. Uma run inteira roda no mesmo backend; o que
  varia por step é modelo, política e instruções.
- **Gates de shell** — o Pulse não roda comando de verificação entre steps.
- **Replay sobrevive só enquanto o daemon vive** — o histórico de eventos de uma
  run está na memória do `EventBus`, e cresce sem teto durante a run. Daemon
  reiniciado (inclusive por divergência de `ENGINE_PROTOCOL` no
  `ensure_daemon`) derruba as runs vivas; o passado delas continua no banco, mas
  reabrir ao vivo deixa de existir.
- App Desktop (consumirá a mesma API HTTP), gateway remoto / pairing.
- Monorepo físico (`engine/` e `cli/` como packages separados).

---

## Referências rápidas

- Uso do produto: [`README.md`](README.md)
- Agentes e o loop de execução, passo a passo: [`docs/agentes.md`](docs/agentes.md)
- Modelo de workflow: [`docs/workflows.md`](docs/workflows.md)
- Armazenamento: [`docs/armazenamento.md`](docs/armazenamento.md)
- Perguntas e aprovação: [`docs/questions.md`](docs/questions.md)
- Logs: [`docs/logs.md`](docs/logs.md)
- OpenAPI: [`contracts/openapi.yaml`](contracts/openapi.yaml)
