"""Agente PROBABILÍSTICO: Rede Bayesiana (pgmpy).

Estrutura (Naive Bayes, fácil de explicar):

                         Causa
     ┌──────────┬──────────┼───────────┬────────────┐
  TipoErro  PassouRetry  CommitTocou  FalhaLote   Historico

As probabilidades (CPTs) foram DEFINIDAS PELO AUTOR (conhecimento de especialista),
inspiradas em [Luo14] (Async Wait é a principal causa de flakiness → timeouts são
típicos de FLAKY) e em [Haben24] (testes que passam no retry também revelam bugs
→ P(passou_retry | BUG_REAL) não é desprezível). Ver playbook.md.

Dados faltantes: o nó simplesmente não é observado e a rede marginaliza sobre ele.
"""
from __future__ import annotations

import logging
import warnings

from ..schema import AgentResult, CAUSAS

warnings.filterwarnings("ignore", category=FutureWarning)
logging.getLogger("pgmpy").setLevel(logging.ERROR)

from pgmpy.factors.discrete import TabularCPD  # noqa: E402
from pgmpy.inference import VariableElimination  # noqa: E402
from pgmpy.models import DiscreteBayesianNetwork  # noqa: E402

# Ordem das causas nas colunas das CPTs
C = CAUSAS  # [BUG_REAL, TESTE_QUEBRADO, FLAKY, AMBIENTE]

PRIORI = [0.25, 0.25, 0.30, 0.20]

# P(evidência | Causa): cada linha = um estado da evidência; colunas na ordem de C
CPTS = {
    "TipoErro": (["timeout", "assertion", "seletor", "rede"], [
        #  BUG   TESTE  FLAKY  AMB
        [0.15, 0.15, 0.55, 0.30],   # timeout
        [0.65, 0.10, 0.20, 0.05],   # assertion
        [0.10, 0.73, 0.15, 0.05],   # seletor
        [0.10, 0.02, 0.10, 0.60],   # rede
    ]),
    "PassouRetry": (["sim", "nao"], [
        [0.25, 0.05, 0.85, 0.50],
        [0.75, 0.95, 0.15, 0.50],
    ]),
    "CommitTocou": (["sim", "nao"], [
        [0.85, 0.85, 0.25, 0.20],
        [0.15, 0.15, 0.75, 0.80],
    ]),
    "FalhaLote": (["sim", "nao"], [
        [0.20, 0.15, 0.10, 0.80],
        [0.80, 0.85, 0.90, 0.20],
    ]),
    "Historico": (["baixa", "media", "alta"], [   # taxa de falha nas últimas execuções
        [0.85, 0.85, 0.10, 0.50],   # < 5%
        [0.10, 0.10, 0.45, 0.35],   # 5% a 20%
        [0.05, 0.05, 0.45, 0.15],   # > 20%
    ]),
}

ROTULO_NO = {
    "TipoErro": "tipo de erro", "PassouRetry": "passou no retry", "CommitTocou": "commit tocou a área",
    "FalhaLote": "falha em lote", "Historico": "histórico de falhas",
}


def construir_rede() -> DiscreteBayesianNetwork:
    rede = DiscreteBayesianNetwork([("Causa", no) for no in CPTS])
    cpds = [TabularCPD("Causa", 4, [[p] for p in PRIORI], state_names={"Causa": C})]
    for no, (estados, tabela) in CPTS.items():
        cpds.append(TabularCPD(no, len(estados), tabela, evidence=["Causa"], evidence_card=[4],
                               state_names={no: estados, "Causa": C}))
    rede.add_cpds(*cpds)
    assert rede.check_model()
    return rede


def discretizar_historico(taxa: float | None) -> str | None:
    if taxa is None:
        return None
    if taxa < 0.05:
        return "baixa"
    return "media" if taxa <= 0.20 else "alta"


def evidencias_do_caso(meta: dict) -> dict[str, str]:
    sim_nao = lambda v: None if v is None else ("sim" if v else "nao")  # noqa: E731
    ev = {
        "TipoErro": meta.get("tipo_erro"),
        "PassouRetry": sim_nao(meta.get("passou_retry")),
        "CommitTocou": sim_nao(meta.get("commit_tocou_area")),
        "FalhaLote": sim_nao(meta.get("falha_em_lote")),
        "Historico": discretizar_historico(meta.get("taxa_falha_hist")),
    }
    return {k: v for k, v in ev.items() if v is not None}


class AgenteBayes:
    nome = "bayes"

    def __init__(self):
        self.rede = construir_rede()
        self.inferencia = VariableElimination(self.rede)

    def posterior(self, evidencias: dict[str, str]) -> dict[str, float]:
        q = self.inferencia.query(["Causa"], evidence=evidencias, show_progress=False)
        return {estado: float(q.get_value(Causa=estado)) for estado in C}

    def analisar(self, caso: dict) -> AgentResult:
        meta = caso["metadados"]
        ev = evidencias_do_caso(meta)
        probs = self.posterior(ev)
        causa = max(probs, key=probs.get)
        conf = probs[causa]

        explic = ["P(causa | evidências) = " + ", ".join(f"{c}={p:.2f}" for c, p in
                                                         sorted(probs.items(), key=lambda x: -x[1]))]
        faltando = [ROTULO_NO[n] for n in CPTS if n not in ev]
        if faltando:
            explic.append("Não observados (marginalizados): " + ", ".join(faltando))

        # Peso de cada evidência: quanto P(causa vencedora) cai se a evidência for retirada
        impactos = []
        for no in ev:
            sem = {k: v for k, v in ev.items() if k != no}
            p_sem = self.posterior(sem)[causa]
            impactos.append((probs[causa] - p_sem, no))
        impactos.sort(reverse=True)
        for delta, no in impactos:
            sinal = "+" if delta >= 0 else "−"
            explic.append(f"{ROTULO_NO[no]}={ev[no]}: {sinal}{abs(delta):.2f} em P({causa})")
        if conf < 0.5:
            explic.append("Baixa confiança: nenhuma causa passa de 50%.")
        return AgentResult(self.nome, causa, conf, explic, probabilidades=probs,
                           detalhes={"evidencias": ev})
