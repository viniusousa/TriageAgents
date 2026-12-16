"""Roda os 12 casos, compara com o gabarito e faz o teste de ablação.

Uso:
    python run_experiments.py                 # Llama via Ollama (padrão: llama3.1:8b)
    python run_experiments.py --modelo llama3.2:3b
    python run_experiments.py --llm fake      # simulador, só para testar o pipeline

Saídas em results/: resultados_<backend>.json e relatorio_<backend>.md (tabelas para o relatório).
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from triage.coordinator import coordenar
from triage.pipeline import NOMES, TODOS, TriageAgents
from triage.schema import AMBIENTE, BUG_REAL, FLAKY, INDETERMINADO, ROOT, load_cases

CONFIGS = {"Completo": TODOS}
CONFIGS.update({f"Sem {NOMES[a]}": [x for x in TODOS if x != a] for a in TODOS})


def metricas(linhas: list[dict]) -> dict:
    n = len(linhas)
    acertos = sum(l["final"] == l["gabarito"] for l in linhas)
    escondidos = sum(l["gabarito"] == BUG_REAL and l["final"] in (FLAKY, AMBIENTE) for l in linhas)
    falsos = sum(l["final"] == BUG_REAL and l["gabarito"] != BUG_REAL for l in linhas)
    indet = sum(l["final"] == INDETERMINADO for l in linhas)
    conflitos = sum(l["conflito"] for l in linhas)
    return {"acuracia": acertos / n, "acertos": acertos, "n": n, "bugs_escondidos": escondidos,
            "alarmes_falsos": falsos, "indeterminados": indet, "conflitos": conflitos}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default="ollama", choices=["ollama", "fake"])
    ap.add_argument("--modelo", default=None, help="modelo do Ollama (padrão: $OLLAMA_MODEL ou llama3.1:8b)")
    ap.add_argument("--sem-cache", action="store_true")
    args = ap.parse_args()

    sistema = TriageAgents(args.llm, args.modelo, usar_cache=not args.sem_cache)
    backend = sistema.cliente.nome
    tag = re.sub(r"[^\w.-]+", "_", backend.split(" ")[0])
    casos = load_cases()
    print(f"Backend do LLM: {backend} | {len(casos)} casos\n")

    # 1) Roda cada agente UMA vez por caso (a ablação só muda quem entra no coordenador)
    brutos = {}
    t0 = time.time()
    for c in casos:
        print(f"  analisando {c['id']} ({c['tipo']})...", flush=True)
        brutos[c["id"]] = sistema.rodar_agentes(c)
    print(f"\nTempo total dos agentes: {time.time() - t0:.1f}s\n")

    # 2) Ablação
    ablacao, detalhe_completo = {}, []
    for nome_cfg, ativos in CONFIGS.items():
        linhas = []
        for c in casos:
            d = coordenar({a: brutos[c["id"]][a] for a in ativos})
            linhas.append({"caso": c["id"], "tipo": c["tipo"], "gabarito": c["gabarito"]["causa"],
                           "final": d.causa, "criterio": d.criterio, "conflito": d.conflito,
                           "agentes": {a: brutos[c["id"]][a].causa for a in ativos}})
            if nome_cfg == "Completo":
                detalhe_completo.append({**linhas[-1], "decisao": d.to_dict()})
        ablacao[nome_cfg] = metricas(linhas)

    # 3) Acurácia de cada agente sozinho
    sozinho = {}
    for a in TODOS:
        acertos = sum(brutos[c["id"]][a].causa == c["gabarito"]["causa"] for c in casos)
        indet = sum(brutos[c["id"]][a].causa == INDETERMINADO for c in casos)
        sozinho[a] = {"acertos": acertos, "indeterminados": indet}

    # 4) Verificação das saídas do LLM (para a declaração de uso de LLM)
    llm_falhas = [(c["id"], brutos[c["id"]]["llm"].detalhes.get("problemas", [])) for c in casos
                  if not brutos[c["id"]]["llm"].detalhes.get("verificado", False)]
    neuro_rej = [(c["id"], brutos[c["id"]]["neuro"].detalhes.get("rejeitados", {})) for c in casos
                 if brutos[c["id"]]["neuro"].detalhes.get("rejeitados")]

    # ---------------- Saída em Markdown
    md = [f"# Resultados — TriageAgents\n", f"Backend do LLM: `{backend}`\n",
          "## Resultado por caso (sistema completo)\n",
          "| Caso | Tipo | Gabarito | Regras | Bayes | LLM | Neuro | Final | Critério | OK |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for l in detalhe_completo:
        ag = l["agentes"]
        md.append(f"| {l['caso']} | {l['tipo']} | {l['gabarito']} | {ag['regras']} | {ag['bayes']} | {ag['llm']} | "
                  f"{ag['neuro']} | **{l['final']}** | {l['criterio']} | {'✅' if l['final'] == l['gabarito'] else '❌'} |")
    md += ["\n## Teste de ablação\n",
           "| Configuração | Acertos | Acurácia | Bugs escondidos | Alarmes falsos | Indeterminados | Conflitos |",
           "|---|---|---|---|---|---|---|"]
    for cfg, m in ablacao.items():
        md.append(f"| {cfg} | {m['acertos']}/{m['n']} | {m['acuracia']:.0%} | {m['bugs_escondidos']} | "
                  f"{m['alarmes_falsos']} | {m['indeterminados']} | {m['conflitos']} |")
    md += ["\n*Bug escondido* = gabarito BUG_REAL, mas a decisão final foi FLAKY ou AMBIENTE (o bug seria ignorado).\n",
           "## Cada agente sozinho\n", "| Agente | Acertos | Indeterminados |", "|---|---|---|"]
    for a, m in sozinho.items():
        md.append(f"| {NOMES[a]} | {m['acertos']}/{len(casos)} | {m['indeterminados']} |")
    md += ["\n## Verificação das saídas do LLM\n",
           f"- Respostas do agente LLM que falharam na verificação de citações: {len(llm_falhas)}/{len(casos)}"]
    md += [f"  - {cid}: {'; '.join(p)}" for cid, p in llm_falhas]
    md.append(f"- Casos em que o validador neuro-simbólico rejeitou fatos extraídos pelo LLM: {len(neuro_rej)}/{len(casos)}")
    md += [f"  - {cid}: {r}" for cid, r in neuro_rej]

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / f"relatorio_{tag}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / f"resultados_{tag}.json").write_text(json.dumps(
        {"backend": backend, "ablacao": ablacao, "sozinho": sozinho, "casos": detalhe_completo},
        ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("\n".join(md))
    print(f"\nArquivos salvos em {out}/ (relatorio_{tag}.md, resultados_{tag}.json)")


if __name__ == "__main__":
    main()
