"""Monta o sistema e executa os agentes sobre um caso."""
from __future__ import annotations

from .agents.bayes import AgenteBayes
from .agents.llm_agent import AgenteLLM
from .agents.neurosimbolico import AgenteNeuroSimbolico
from .agents.regras import AgenteRegras
from .coordinator import Decisao, coordenar
from .llm_client import criar_cliente
from .schema import AgentResult

TODOS = ["regras", "bayes", "llm", "neuro"]
NOMES = {"regras": "Regras (simbólico)", "bayes": "Rede Bayesiana", "llm": "LLM",
         "neuro": "Neuro-simbólico"}


class TriageAgents:
    def __init__(self, llm: str = "ollama", modelo: str | None = None, usar_cache: bool = True):
        self.cliente = criar_cliente(llm, modelo, usar_cache)
        self.agentes = {
            "regras": AgenteRegras(),
            "bayes": AgenteBayes(),
            "llm": AgenteLLM(self.cliente),
            "neuro": AgenteNeuroSimbolico(self.cliente),
        }

    def rodar_agentes(self, caso: dict, ativos: list[str] | None = None) -> dict[str, AgentResult]:
        return {n: self.agentes[n].analisar(caso) for n in (ativos or TODOS)}

    def triar(self, caso: dict, ativos: list[str] | None = None) -> Decisao:
        return coordenar(self.rodar_agentes(caso, ativos))
