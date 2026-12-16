# Playbook de Triagem de Falhas em Testes E2E (TriageAgents)

> Protocolo **fictício e educacional**, escrito para o projeto da disciplina de IA (2026.2).
> Fundamentado em:
> - **[Luo14]** Q. Luo, F. Hariri, L. Eloussi, D. Marinov. *An Empirical Analysis of Flaky Tests*. FSE 2014.
> - **[Haben24]** G. Haben, S. Habchi, J. Micco, M. Harman, M. Papadakis, M. Cordy, Y. Le Traon. *The Importance of Accounting for Execution Failures when Predicting Test Flakiness*. ASE 2024.
> - Documentação do Playwright (retries, auto-waiting, mensagens de erro de locators).

Causas possíveis: `BUG_REAL`, `TESTE_QUEBRADO`, `FLAKY`, `AMBIENTE`.

Cada item tem um **ID** (citado pelos agentes), a **causa** a que se refere e um **tipo**:
- **[regra]**: critério determinístico, implementado no motor de regras;
- **[orientação]**: julgamento sob incerteza, que depende do peso de várias evidências (histórico, contexto). Não vira regra rígida.

---

## Itens

### PB-01 · AMBIENTE · [regra]
Erros de rede ou infraestrutura (`ECONNREFUSED`, `ECONNRESET`, `net::ERR_*`, HTTP 502/503) indicam problema de ambiente. **Ação:** reexecutar o pipeline e avisar a equipe de infraestrutura.

### PB-02 · AMBIENTE · [regra]
Vários testes (3 ou mais) falhando no mesmo build, quando o commit não altera a área testada, indicam problema de ambiente (serviço fora do ar, feature flag de staging, massa de dados). **Ação:** reexecutar o pipeline e avisar a infraestrutura.

### PB-03 · TESTE_QUEBRADO · [regra]
Locator não encontrado (`element(s) not found`, `resolved to 0 elements`) que falha também no retry, após um commit que alterou a interface da área testada, indica teste desatualizado. **Ação:** atualizar o teste (seletor ou fluxo).

### PB-04 · BUG_REAL · [regra]
Asserção que falha de forma determinística (falha também no retry) após um commit que alterou a área testada indica bug real na aplicação. **Ação:** abrir bug e bloquear o merge.

### PB-05 · FLAKY · [regra]
Timeout que passa no retry é o padrão típico de espera assíncrona (*Async Wait*), a categoria mais comum de flakiness em [Luo14]. **Ação:** quarentenar o teste e abrir uma issue de estabilização.

### PB-06 · FLAKY · [regra]
Falha que passa no retry, sem commit que toque a área testada, indica flakiness (concorrência ou dependência de ordem, as outras categorias mais comuns em [Luo14]). **Ação:** quarentenar o teste e abrir uma issue de estabilização.

### PB-07 · FLAKY · [orientação]
Um histórico de falhas intermitentes (acima de 5% nas últimas execuções) reforça a hipótese de flaky.

### PB-08 · BUG_REAL · [orientação]
Passar no retry **não prova** que o teste é flaky. Em [Haben24], cerca de 1/3 das falhas de regressão foram reveladas por testes que já tinham se comportado como flaky. Um teste estável (sem falhas no histórico) que começa a falhar logo após um commit na sua área deve ser tratado como **suspeita de bug** (por exemplo, uma regressão de desempenho que causa timeout). **Ação:** não quarentenar; abrir bug ou pedir revisão humana.

### PB-09 · BUG_REAL · [orientação]
Erro de rede restrito a **um único teste**, após um commit que altera a configuração ou o endpoint do serviço usado por esse teste, sugere bug de configuração no código, não problema de ambiente. **Ação:** abrir bug e bloquear o merge.

### PB-10 · INDETERMINADO · [orientação]
Sem dados suficientes (sem retry, sem histórico, sem informação de commit ou com log truncado), a triagem deve ir para **revisão humana**, com coleta dos dados faltantes.
