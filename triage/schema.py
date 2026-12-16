"""Tipos e constantes compartilhados por todos os agentes."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = ROOT / "cases"
PLAYBOOK_PATH = ROOT / "playbook.md"

BUG_REAL = "BUG_REAL"
TESTE_QUEBRADO = "TESTE_QUEBRADO"
FLAKY = "FLAKY"
AMBIENTE = "AMBIENTE"
INDETERMINADO = "INDETERMINADO"

CAUSAS = [BUG_REAL, TESTE_QUEBRADO, FLAKY, AMBIENTE]

ACOES = {
    BUG_REAL: "Abrir bug e bloquear o merge",
    TESTE_QUEBRADO: "Atualizar o teste (seletor/fluxo)",
    FLAKY: "Quarentenar o teste e abrir issue de estabilização",
    AMBIENTE: "Reexecutar o pipeline e avisar a infraestrutura",
    INDETERMINADO: "Revisão humana: coletar os dados faltantes",
}

# Fatos usados pelos agentes simbólicos (valores possíveis; None = desconhecido)
TIPOS_ERRO = ["timeout", "assertion", "seletor", "rede"]
FATOS = ["tipo_erro", "passou_retry", "commit_tocou_area", "falha_em_lote"]


@dataclass
class AgentResult:
    """Saída padronizada de qualquer agente."""
    agente: str
    causa: str                      # uma de CAUSAS ou INDETERMINADO
    confianca: float                # 0..1
    explicacao: list[str] = field(default_factory=list)
    probabilidades: dict[str, float] | None = None
    detalhes: dict[str, Any] = field(default_factory=dict)

    @property
    def acao(self) -> str:
        return ACOES[self.causa]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["acao"] = self.acao
        return d


def load_case(case_id_or_path: str) -> dict:
    p = Path(case_id_or_path)
    if not p.exists():
        matches = sorted(CASES_DIR.glob(f"{case_id_or_path}*.json"))
        if not matches:
            raise FileNotFoundError(f"Caso '{case_id_or_path}' não encontrado em {CASES_DIR}")
        p = matches[0]
    return json.loads(p.read_text(encoding="utf-8"))


def load_cases() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CASES_DIR.glob("*.json"))]


def load_playbook() -> str:
    return PLAYBOOK_PATH.read_text(encoding="utf-8")


def playbook_items() -> dict[str, dict]:
    """Lê o playbook e devolve {ID: {causa, tipo, texto}}. Usado para verificar citações do LLM."""
    text = load_playbook()
    items: dict[str, dict] = {}
    pattern = re.compile(r"^### (PB-\d+) · (\w+) · \[(\w+)\]\n(.+?)(?=\n### |\Z)", re.M | re.S)
    for m in pattern.finditer(text):
        items[m.group(1)] = {"causa": m.group(2), "tipo": m.group(3), "texto": m.group(4).strip()}
    return items
