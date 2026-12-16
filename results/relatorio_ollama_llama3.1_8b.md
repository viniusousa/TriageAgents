# Resultados — TriageAgents

Backend do LLM: `ollama:llama3.1:8b`

## Resultado por caso (sistema completo)

| Caso | Tipo | Gabarito | Regras | Bayes | LLM | Neuro | Final | Critério | OK |
|---|---|---|---|---|---|---|---|---|---|
| caso01 | facil | BUG_REAL | BUG_REAL | BUG_REAL | TESTE_QUEBRADO | BUG_REAL | **BUG_REAL** | seguranca | ✅ |
| caso02 | facil | TESTE_QUEBRADO | TESTE_QUEBRADO | TESTE_QUEBRADO | TESTE_QUEBRADO | INDETERMINADO | **TESTE_QUEBRADO** | consenso | ✅ |
| caso03 | facil | FLAKY | FLAKY | FLAKY | FLAKY | INDETERMINADO | **FLAKY** | consenso | ✅ |
| caso04 | facil | AMBIENTE | AMBIENTE | AMBIENTE | AMBIENTE | AMBIENTE | **AMBIENTE** | consenso | ✅ |
| caso05 | ambiguo | FLAKY | FLAKY | FLAKY | FLAKY | INDETERMINADO | **FLAKY** | consenso | ✅ |
| caso06 | ambiguo | FLAKY | FLAKY | FLAKY | FLAKY | INDETERMINADO | **FLAKY** | consenso | ✅ |
| caso07 | ambiguo | AMBIENTE | AMBIENTE | TESTE_QUEBRADO | TESTE_QUEBRADO | INDETERMINADO | **TESTE_QUEBRADO** | voto | ❌ |
| caso08 | faltante | FLAKY | INDETERMINADO | FLAKY | FLAKY | INDETERMINADO | **FLAKY** | consenso | ✅ |
| caso09 | faltante | BUG_REAL | INDETERMINADO | BUG_REAL | BUG_REAL | INDETERMINADO | **BUG_REAL** | consenso | ✅ |
| caso10 | faltante | TESTE_QUEBRADO | INDETERMINADO | TESTE_QUEBRADO | FLAKY | INDETERMINADO | **BUG_REAL** | seguranca | ❌ |
| caso11 | conflito | BUG_REAL | FLAKY | BUG_REAL | FLAKY | INDETERMINADO | **BUG_REAL** | seguranca | ✅ |
| caso12 | conflito | BUG_REAL | AMBIENTE | BUG_REAL | AMBIENTE | AMBIENTE | **BUG_REAL** | seguranca | ✅ |

## Teste de ablação

| Configuração | Acertos | Acurácia | Bugs escondidos | Alarmes falsos | Indeterminados | Conflitos |
|---|---|---|---|---|---|---|
| Completo | 10/12 | 83% | 0 | 1 | 0 | 5 |
| Sem Regras (simbólico) | 10/12 | 83% | 0 | 1 | 0 | 4 |
| Sem Rede Bayesiana | 9/12 | 75% | 2 | 0 | 0 | 2 |
| Sem LLM | 12/12 | 100% | 0 | 0 | 0 | 3 |
| Sem Neuro-simbólico | 10/12 | 83% | 0 | 1 | 0 | 5 |

*Bug escondido* = gabarito BUG_REAL, mas a decisão final foi FLAKY ou AMBIENTE (o bug seria ignorado).

## Cada agente sozinho

| Agente | Acertos | Indeterminados |
|---|---|---|
| Regras (simbólico) | 7/12 | 3 |
| Rede Bayesiana | 11/12 | 0 |
| LLM | 7/12 | 0 |
| Neuro-simbólico | 2/12 | 9 |

## Verificação das saídas do LLM

- Respostas do agente LLM que falharam na verificação de citações: 0/12
- Casos em que o validador neuro-simbólico rejeitou fatos extraídos pelo LLM: 7/12
  - caso03: {'passou_retry': False, 'falha_em_lote': True}
  - caso05: {'passou_retry': False, 'falha_em_lote': True}
  - caso06: {'passou_retry': False, 'commit_tocou_area': True, 'falha_em_lote': True}
  - caso07: {'commit_tocou_area': True}
  - caso08: {'passou_retry': False, 'falha_em_lote': True}
  - caso10: {'tipo_erro': 'timeout'}
  - caso11: {'passou_retry': False}
