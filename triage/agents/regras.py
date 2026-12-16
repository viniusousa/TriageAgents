"""Agente SIMBÓLICO: motor de regras com encadeamento progressivo (forward chaining).

- Base de fatos: dicionário {nome: valor}; valor None = desconhecido.
- Uma condição sobre fato desconhecido NÃO é satisfeita (a regra fica "bloqueada").
- O motor dispara regras até não haver nada novo (ponto fixo).
- A explicação é o rastro das regras disparadas, com a fonte no playbook.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..schema import (AgentResult, AMBIENTE, BUG_REAL, FLAKY, INDETERMINADO,
                      TESTE_QUEBRADO)

# Condição = (fato, valor esperado). Todas precisam ser verdadeiras (conjunção).
Cond = tuple[str, object]


@dataclass(frozen=True)
class Regra:
    id: str
    se: tuple[Cond, ...]
    entao: tuple[str, object]       # (fato, valor) a ser adicionado
    fonte: str                       # item do playbook


# ---------------------------------------------------------------------------
# Base de regras (implementa os itens [regra] do playbook)
# ---------------------------------------------------------------------------
REGRAS: list[Regra] = [
    # Fatos intermediários
    Regra("R01", (("passou_retry", True),), ("falha_intermitente", True), "PB-05/PB-06"),
    Regra("R02", (("passou_retry", False),), ("falha_deterministica", True), "PB-03/PB-04"),
    Regra("R03", (("tipo_erro", "rede"),), ("sinal_infra", True), "PB-01"),
    Regra("R04", (("falha_em_lote", True), ("commit_tocou_area", False)), ("sinal_infra", True), "PB-02"),
    Regra("R05", (("tipo_erro", "seletor"), ("commit_tocou_area", True)), ("mudanca_ui", True), "PB-03"),
    # Conclusões (causa)
    Regra("R06", (("sinal_infra", True),), ("causa", AMBIENTE), "PB-01/PB-02"),
    Regra("R07", (("mudanca_ui", True), ("falha_deterministica", True)), ("causa", TESTE_QUEBRADO), "PB-03"),
    Regra("R08", (("tipo_erro", "assertion"), ("falha_deterministica", True), ("commit_tocou_area", True)),
          ("causa", BUG_REAL), "PB-04"),
    Regra("R09", (("falha_intermitente", True), ("tipo_erro", "timeout")), ("causa", FLAKY), "PB-05"),
    Regra("R10", (("falha_intermitente", True), ("commit_tocou_area", False)), ("causa", FLAKY), "PB-06"),
]

# Se mais de uma causa for derivada, vence a de maior prioridade
# (princípio de segurança: na dúvida, não esconder bug).
PRIORIDADE = {BUG_REAL: 4, TESTE_QUEBRADO: 3, AMBIENTE: 2, FLAKY: 1}


def _fmt(v: object) -> str:
    return {True: "sim", False: "não", None: "?"}.get(v, str(v)) if isinstance(v, (bool, type(None))) else str(v)


def forward_chaining(fatos_iniciais: dict, regras: list[Regra] = REGRAS) -> dict:
    """Executa o motor. Devolve fatos finais, conclusões, rastro e regras bloqueadas."""
    fatos = {k: v for k, v in fatos_iniciais.items()}
    causas: list[tuple[str, str]] = []           # (causa, id da regra)
    rastro: list[str] = []
    disparadas: set[str] = set()

    mudou = True
    while mudou:
        mudou = False
        for r in regras:
            if r.id in disparadas:
                continue
            if all(fatos.get(f) == v for f, v in r.se):
                disparadas.add(r.id)
                mudou = True
                cond_txt = " ∧ ".join(f"{f}={_fmt(v)}" for f, v in r.se)
                alvo, valor = r.entao
                rastro.append(f"{r.id} [{r.fonte}]: {cond_txt} ⇒ {alvo}={_fmt(valor)}")
                if alvo == "causa":
                    causas.append((valor, r.id))
                else:
                    fatos[alvo] = valor

    # Regras que não puderam ser avaliadas por falta de dado (explica os INDETERMINADOS).
    # Um fato derivado é "incerto" se as regras que o produzem dependem de fato desconhecido.
    desconhecidos = {f for f, v in fatos_iniciais.items() if v is None}
    incertos = set(desconhecidos)
    mudou = True
    while mudou:
        mudou = False
        for r in regras:
            alvo = r.entao[0]
            if alvo != "causa" and alvo not in incertos and any(f in incertos for f, _ in r.se):
                incertos.add(alvo)
                mudou = True
    bloqueadas = []
    if desconhecidos:
        bloqueadas.append("Fatos desconhecidos: " + ", ".join(sorted(desconhecidos)))
        ids = [r.id for r in regras if r.id not in disparadas and any(f in incertos for f, _ in r.se)]
        if ids:
            bloqueadas.append("Regras que dependem deles e não puderam ser avaliadas: " + ", ".join(ids))

    return {"fatos": fatos, "causas": causas, "rastro": rastro, "bloqueadas": bloqueadas}


def decidir(saida: dict, nome_agente: str = "regras") -> AgentResult:
    causas = saida["causas"]
    explic = list(saida["rastro"]) or ["Nenhuma regra disparou."]
    if not causas:
        explic += saida["bloqueadas"]
        return AgentResult(nome_agente, INDETERMINADO, 0.0, explic, detalhes=saida)

    distintas = {c for c, _ in causas}
    vencedora = max(distintas, key=lambda c: PRIORIDADE[c])
    conf = 1.0
    if len(distintas) > 1:
        conf = 0.7
        outras = ", ".join(sorted(distintas - {vencedora}))
        explic.append(f"Conflito interno entre regras ({outras}); venceu {vencedora} por prioridade de segurança.")
    return AgentResult(nome_agente, vencedora, conf, explic, detalhes=saida)


class AgenteRegras:
    nome = "regras"

    def analisar(self, caso: dict) -> AgentResult:
        fatos = {k: caso["metadados"].get(k) for k in
                 ("tipo_erro", "passou_retry", "commit_tocou_area", "falha_em_lote")}
        return decidir(forward_chaining(fatos), self.nome)
