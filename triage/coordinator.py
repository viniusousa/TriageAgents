"""Coordenador: combina as respostas dos agentes e resolve conflitos.

Política (em ordem):
  1. CONSENSO — todos os agentes que concluíram algo concordam → essa é a decisão.
  2. SEGURANÇA — "na dúvida, não esconder bug" (playbook PB-08, [Haben24]):
     se a Rede Bayesiana dá P(BUG_REAL) ≥ 0,40, ou um agente simbólico (regras/neuro)
     concluiu BUG_REAL, a decisão é BUG_REAL. O LLM sozinho NÃO aciona esta regra
     (sua saída não é verificável o bastante para bloquear um merge).
  3. VOTO PONDERADO — regras e neuro valem 1,0; o LLM vale 0,8 (0,4 se a verificação
     de citações falhou); a Rede Bayesiana distribui 1,0 proporcionalmente às probabilidades.
Se nenhum agente concluiu nada → INDETERMINADO (revisão humana).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .schema import ACOES, BUG_REAL, CAUSAS, INDETERMINADO, AgentResult

LIMIAR_SEGURANCA = 0.40
PESOS = {"regras": 1.0, "neuro": 1.0, "llm": 0.8, "bayes": 1.0}


@dataclass
class Decisao:
    causa: str
    confianca: float
    criterio: str                     # consenso | seguranca | voto | sem_dados
    conflito: bool
    resumo_conflito: str
    placar: dict[str, float]
    agentes: dict[str, AgentResult] = field(default_factory=dict)
    justificativa: list[str] = field(default_factory=list)

    @property
    def acao(self) -> str:
        return ACOES[self.causa]

    def to_dict(self) -> dict:
        return {"causa": self.causa, "acao": self.acao, "confianca": round(self.confianca, 3),
                "criterio": self.criterio, "conflito": self.conflito,
                "resumo_conflito": self.resumo_conflito, "placar": self.placar,
                "justificativa": self.justificativa,
                "agentes": {k: v.to_dict() for k, v in self.agentes.items()}}


def coordenar(resultados: dict[str, AgentResult]) -> Decisao:
    validos = {n: r for n, r in resultados.items() if r.causa != INDETERMINADO}
    opinioes = {n: r.causa for n, r in validos.items()}
    distintas = set(opinioes.values())
    conflito = len(distintas) > 1
    resumo = " vs ".join(f"{n}→{c}" for n, c in opinioes.items()) if conflito else ""

    # Placar do voto ponderado (calculado sempre, para transparência)
    placar = {c: 0.0 for c in CAUSAS}
    for n, r in validos.items():
        if n == "bayes" and r.probabilidades:
            for c, p in r.probabilidades.items():
                placar[c] += PESOS["bayes"] * p
        else:
            peso = PESOS.get(n, 0.5)
            if n == "llm" and not r.detalhes.get("verificado", False):
                peso /= 2
            placar[r.causa] += peso
    total = sum(placar.values()) or 1.0
    placar = {c: round(v, 3) for c, v in placar.items()}

    def dec(causa, conf, criterio, just):
        return Decisao(causa, conf, criterio, conflito, resumo, placar, resultados, just)

    if not validos:
        faltas = [r.explicacao[-1] for r in resultados.values() if r.explicacao]
        return dec(INDETERMINADO, 0.0, "sem_dados",
                   ["Nenhum agente conseguiu concluir; encaminhar para revisão humana (PB-10)."] + faltas[:2])

    if not conflito:
        causa = distintas.pop()
        return dec(causa, placar[causa] / total, "consenso",
                   [f"Todos os agentes que concluíram ({', '.join(validos)}) apontam {causa}."])

    # Regra de segurança
    bayes = resultados.get("bayes")
    p_bug = bayes.probabilidades.get(BUG_REAL, 0.0) if bayes and bayes.probabilidades else 0.0
    simb_bug = [n for n in ("regras", "neuro") if opinioes.get(n) == BUG_REAL]
    if p_bug >= LIMIAR_SEGURANCA or simb_bug:
        motivos = []
        if p_bug >= LIMIAR_SEGURANCA:
            motivos.append(f"Rede Bayesiana: P(BUG_REAL)={p_bug:.2f} ≥ {LIMIAR_SEGURANCA}")
        if simb_bug:
            motivos.append(f"agente(s) simbólico(s) concluíram BUG_REAL: {', '.join(simb_bug)}")
        return dec(BUG_REAL, max(p_bug, placar[BUG_REAL] / total), "seguranca",
                   [f"Conflito detectado ({resumo}).",
                    "Regra de segurança (PB-08, Haben et al. 2024): na dúvida, não esconder bug — "
                    + "; ".join(motivos) + "."])

    causa = max(placar, key=placar.get)
    return dec(causa, placar[causa] / total, "voto",
               [f"Conflito detectado ({resumo}).",
                "Resolvido por voto ponderado: " + ", ".join(f"{c}={v:.2f}" for c, v in placar.items()) + "."])
