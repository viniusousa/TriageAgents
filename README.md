# TriageAgents

**Um Sistema Multiagente Híbrido e Explicável para Triagem de Falhas em Testes Automatizados**

Projeto da disciplina de Inteligência Artificial (2026.2), IC/UFAL. Uso **exclusivamente educacional**: os casos, o playbook e os logs são sintéticos.

Quando um teste E2E (Playwright) falha no CI, o sistema decide a **causa** da falha e recomenda uma **ação**:

| Causa | Ação recomendada |
|---|---|
| `BUG_REAL` | Abrir bug e bloquear o merge |
| `TESTE_QUEBRADO` | Atualizar o teste (seletor/fluxo) |
| `FLAKY` | Quarentenar o teste e abrir issue de estabilização |
| `AMBIENTE` | Reexecutar o pipeline e avisar a infraestrutura |
| `INDETERMINADO` | Revisão humana: coletar os dados faltantes |

---

## Arquitetura

```
              ┌────────────────────── CASO (JSON) ──────────────────────┐
              │   metadados estruturados    │    relato bruto do CI     │
              └────────────┬────────────────┴─────────────┬─────────────┘
                ┌─────────────────┼──────────┐       ┌────────┴──────────────┐
                ▼                 ▼          │       ▼                       ▼
        ┌──────────────┐  ┌──────────────┐   │ ┌──────────────┐   ┌──────────────────────┐
        │ 1. REGRAS    │  │ 2. REDE      │   │ │ 3. LLM       │   │ 4. NEURO-SIMBÓLICO   │
        │ forward      │  │ BAYESIANA    │   │ │ Llama +      │   │ Llama extrai fatos → │
        │ chaining     │  │ (pgmpy)      │   │ │ playbook     │   │ validador simbólico →│
        │              │  │              │   │ │              │   │ motor de regras      │
        │ explica pelo │  │ explica pelas│   │ │ explica pelas│   │ explica pelos fatos  │
        │ rastro       │  │ probabilidade│   │ │ citações     │   │ aceitos + rastro     │
        └──────┬───────┘  └──────┬───────┘   │ └──────┬───────┘   └──────────┬───────────┘
               └─────────────────┴───────────┼────────┴──────────────────────┘
                                             ▼
                              ┌───────────────────────────────┐
                              │ COORDENADOR                   │
                              │ 1. consenso                   │
                              │ 2. segurança (não esconder bug)│
                              │ 3. voto ponderado             │
                              └──────────────┬────────────────┘
                                             ▼
                          decisão + ação + explicação + conflitos
```

| Agente | Arquivo | Entrada | Como raciocina | Como explica |
|---|---|---|---|---|
| Regras | `triage/agents/regras.py` | metadados | 10 regras, encadeamento progressivo com fatos intermediários | rastro das regras disparadas (com o item do playbook) e regras bloqueadas por falta de dado |
| Rede Bayesiana | `triage/agents/bayes.py` | metadados + histórico | Naive Bayes com 6 nós; inferência exata por eliminação de variáveis | P(causa \| evidências) e o peso de cada evidência (*leave-one-out*) |
| LLM | `triage/agents/llm_agent.py` | relato bruto + playbook | Llama via Ollama, temperatura 0 | justificativa + citações do playbook, **verificadas automaticamente** |
| Neuro-simbólico | `triage/agents/neurosimbolico.py` | só o relato bruto | Llama extrai fatos → validador simbólico (restrições sobre o texto) → **mesmo motor de regras** | fatos aceitos/rejeitados + rastro das regras |
| Coordenador | `triage/coordinator.py` | saídas dos agentes | consenso → regra de segurança → voto ponderado | justificativa da decisão e conflitos lado a lado |

**Por que o neuro-simbólico "combina de fato os dois mundos":** o LLM não decide nada. Ele só transforma texto livre em fatos estruturados (com evidência). Cada fato passa por restrições simbólicas (por exemplo, "falha_em_lote=true exige ≥3 testes falhando no resumo"; "timeout não vale se o relato contém `element(s) not found`"). Fatos rejeitados viram "desconhecido". A conclusão vem do motor de regras sobre os fatos aceitos.

---

## Instalação

Pré-requisitos: **Python 3.10+** e **[Ollama](https://ollama.com/download)**.

```bash
# 1. Ambiente Python
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Llama local (em outro terminal, se o Ollama não estiver rodando como serviço)
ollama serve
ollama pull llama3.1:8b            # ~4,9 GB. Pouca RAM? use: ollama pull llama3.2:3b
```

Para usar outro modelo: `export OLLAMA_MODEL=llama3.2:3b` (ou `--modelo llama3.2:3b` nos comandos).
Para Ollama em outra máquina: `export OLLAMA_HOST=http://IP:11434`.

## Como rodar

```bash
python demo.py --listar                 # lista os 12 casos
python demo.py caso11 --gabarito        # DEMO: caso com conflito entre agentes
streamlit run app.py                    # mesma demo com interface web

python run_experiments.py               # 12 casos + ablação → results/relatorio_ollama_<modelo>.md
python -m pytest -q                     # testes (não precisam do Ollama)
```

Sem Ollama instalado, use `--llm fake` (ex.: `python demo.py caso11 --llm fake`). Esse modo é um **simulador por regex**, só para testar o pipeline. **Não use os números dele no relatório.**

As respostas do Llama ficam em cache em `.cache/llm/` (reexecuções ficam rápidas e idênticas). Para forçar novas chamadas: `python run_experiments.py --sem-cache` ou apague a pasta.

Na primeira execução, cada caso faz 2 chamadas ao Llama (agente LLM + neuro-simbólico). Num notebook sem GPU, conte com alguns minutos para os 12 casos.

---

## Base de casos (`cases/`)

12 casos sintéticos em JSON. Cada um tem: `metadados` (o que um painel de CI exportaria), `relato_ci` (log bruto do Playwright + commit + histórico) e `gabarito` (causa, ação, explicação da falha injetada e fonte no playbook).

| Caso | Tipo | Situação | Gabarito |
|---|---|---|---|
| caso01 | fácil | Total do carrinho errado após cupom | BUG_REAL |
| caso02 | fácil | Botão de login renomeado | TESTE_QUEBRADO |
| caso03 | fácil | Busca com timeout intermitente | FLAKY |
| caso04 | fácil | API de staging fora do ar | AMBIENTE |
| caso05 | ambíguo | Timeout na busca após mudança só de CSS | FLAKY |
| caso06 | ambíguo | Ordem da lista de pedidos varia | FLAKY |
| caso07 | ambíguo | Feature flag desligou componente no staging | AMBIENTE |
| caso08 | dados faltantes | Painel não exportou o retry (o log mostra) | FLAKY |
| caso09 | dados faltantes | Build manual sem dados do commit | BUG_REAL |
| caso10 | dados faltantes | Log truncado em teste novo | TESTE_QUEBRADO |
| caso11 | **conflito (demo)** | Timeout no checkout após commit de performance | BUG_REAL |
| caso12 | conflito | Conexão recusada só no pagamento após mudança de config | BUG_REAL |

O protocolo usado como fonte é o `playbook.md`, fundamentado em:
- **Luo, Hariri, Eloussi, Marinov.** *An Empirical Analysis of Flaky Tests.* FSE 2014.
- **Haben, Habchi, Micco, Harman, Papadakis, Cordy, Le Traon.** *The Importance of Accounting for Execution Failures when Predicting Test Flakiness.* ASE 2024.

## Experimentos

`run_experiments.py` roda cada agente uma vez por caso e depois combina as respostas em 5 configurações (completo e sem cada agente). Métricas:
- **acurácia** da causa em relação ao gabarito;
- **bugs escondidos**: gabarito BUG_REAL, mas a decisão foi FLAKY ou AMBIENTE (o bug seria ignorado);
- **alarmes falsos**: decisão BUG_REAL sem ser bug;
- **indeterminados** e **conflitos** detectados;
- acurácia de **cada agente sozinho**;
- quantas respostas do LLM **falharam na verificação** e quantos fatos o validador neuro-simbólico **rejeitou** (para a declaração de uso de LLM).

## Atendimento aos requisitos

| Requisito | Onde |
|---|---|
| 4 agentes com explicação própria | `triage/agents/` |
| Neuro-simbólico real (LLM extrai, regras validam e inferem) | `triage/agents/neurosimbolico.py` |
| Cooperação e resolução de conflitos | `triage/coordinator.py` |
| ≥10 casos: fáceis, ambíguos, com dados faltantes, ≥2 conflitos, gabarito e fonte | `cases/`, `playbook.md` |
| Teste de ablação | `run_experiments.py` |
| Código executável + README | este repositório |
| Demo com conflito | `python demo.py caso11` ou `streamlit run app.py` |

---

## Declaração de uso de LLM (modelo para o relatório)

**No sistema**
- Modelo: Llama 3.1 8B Instruct (via Ollama, local), temperatura 0, seed 42.
- Para quê: (a) agente LLM, que classifica a falha citando o playbook; (b) extrator de fatos do agente neuro-simbólico.
- Como as saídas são verificadas: (a) causa restrita ao domínio, citações conferidas contra os IDs do playbook e coerência entre a causa e o item citado. Respostas não verificadas têm o peso reduzido pela metade no coordenador e não podem acionar a regra de segurança. (b) Cada fato extraído passa por restrições simbólicas sobre o texto do relato. Fatos rejeitados são tratados como desconhecidos.

**No desenvolvimento** *(preencha com o que vocês realmente fizeram)*
- Código, casos sintéticos e playbook: gerados com auxílio de IA (Claude) e revisados pelo grupo: ___
- O que foi alterado depois da revisão: ___

**Limitações observadas** *(preencha com `results/relatorio_*.md`)*
- Alucinações detectadas (citações inexistentes ou incoerentes): ___
- Fatos rejeitados pelo validador: ___
- Como lidamos: verificação automática, peso reduzido, regra de segurança independente do LLM.

## Limitações conhecidas

- As tabelas de probabilidade da Rede Bayesiana e os casos foram definidos pelo mesmo autor. Há risco de a rede "acertar" por ter sido calibrada com os mesmos cenários em mente. Discuta isso como ameaça à validade.
- 12 casos sintéticos não permitem conclusões estatísticas; os resultados ilustram o comportamento dos paradigmas.
- O validador neuro-simbólico depende do formato de saída do Playwright (regex).
- O "protocolo" é um playbook escrito para o projeto, fundamentado na literatura, e não um padrão oficial.
