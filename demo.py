"""Demo no terminal: triagem completa de um caso, com a explicação de cada agente.

Uso:
    python demo.py caso11              # caso da demo (conflito entre agentes)
    python demo.py caso03 --llm fake   # sem Ollama (simulador)
    python demo.py --listar
"""
from __future__ import annotations

import argparse
import sys
import textwrap

from triage.pipeline import NOMES, TriageAgents
from triage.schema import load_case, load_cases

COR = sys.stdout.isatty()


def c(txt, cod):
    return f"\033[{cod}m{txt}\033[0m" if COR else txt


def titulo(txt):
    print("\n" + c("═" * 78, "90"))
    print(c(f" {txt}", "1;36"))
    print(c("═" * 78, "90"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("caso", nargs="?", default="caso11")
    ap.add_argument("--llm", default="ollama", choices=["ollama", "fake"])
    ap.add_argument("--modelo", default=None)
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--gabarito", action="store_true", help="mostra o gabarito no final")
    args = ap.parse_args()

    if args.listar:
        for cs in load_cases():
            print(f"{cs['id']}  [{cs['tipo']:<9}] {cs['titulo']}")
        return

    caso = load_case(args.caso)
    sistema = TriageAgents(args.llm, args.modelo)

    titulo(f"TriageAgents — {caso['id']}: {caso['titulo']}")
    print(textwrap.fill(caso["descricao"], 78))
    print(c("\nRelato do CI (entrada do LLM e do neuro-simbólico):", "1"))
    print(textwrap.indent(caso["relato_ci"], "  │ ", lambda _: True))
    print(c("\nMetadados estruturados (entrada das regras e da Rede Bayesiana):", "1"))
    for k, v in caso["metadados"].items():
        print(f"  • {k}: {v if v is not None else c('desconhecido', '33')}")

    print(c(f"\n(LLM: {sistema.cliente.nome})", "90"))
    decisao = sistema.triar(caso)

    for nome, r in decisao.agentes.items():
        titulo(f"{NOMES[nome]} → {r.causa}  (confiança {r.confianca:.2f})")
        for linha in r.explicacao:
            print(textwrap.fill(linha, 78, initial_indent="  ", subsequent_indent="    "))

    titulo("COORDENADOR")
    if decisao.conflito:
        print(c(f"  ⚠ CONFLITO: {decisao.resumo_conflito}", "1;33"))
    for linha in decisao.justificativa:
        print(textwrap.fill(linha, 78, initial_indent="  ", subsequent_indent="    "))
    print(f"  Placar do voto ponderado: " + ", ".join(f"{k}={v:.2f}" for k, v in decisao.placar.items()))
    print()
    print(c(f"  DECISÃO: {decisao.causa}  (critério: {decisao.criterio}, confiança {decisao.confianca:.2f})", "1;32"))
    print(c(f"  AÇÃO:    {decisao.acao}", "1;32"))

    if args.gabarito:
        g = caso["gabarito"]
        ok = "✅" if g["causa"] == decisao.causa else "❌"
        titulo(f"GABARITO {ok}: {g['causa']}")
        print(textwrap.fill(g["explicacao"], 78, initial_indent="  ", subsequent_indent="  "))
        print(f"  Fonte: {', '.join(g['fonte'])}")


if __name__ == "__main__":
    main()
