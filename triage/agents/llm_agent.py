"""Agente LLM: lê o relato bruto do CI + o playbook e justifica com base no protocolo.

Verificação automática da saída (exigida na declaração de uso de LLM):
  1. a causa precisa pertencer ao domínio (senão vira INDETERMINADO);
  2. toda citação precisa ser um ID existente no playbook (senão: possível alucinação);
  3. pelo menos um item citado precisa se referir à mesma causa afirmada (coerência).
Se 2 ou 3 falham, a resposta é marcada como NÃO VERIFICADA e o coordenador reduz o peso dela.
"""
from __future__ import annotations

from ..llm_client import LLMError
from ..schema import CAUSAS, INDETERMINADO, AgentResult, load_playbook, playbook_items

SYSTEM = """Você é um engenheiro de qualidade fazendo a TRIAGEM de uma falha de teste E2E no CI.
Use SOMENTE o PLAYBOOK fornecido como protocolo. Classifique a causa da falha em exatamente uma de:
BUG_REAL, TESTE_QUEBRADO, FLAKY, AMBIENTE, INDETERMINADO.
Cite os IDs dos itens do playbook (ex.: "PB-04") que fundamentam sua conclusão.
Responda APENAS com um objeto JSON no formato:
{"causa": "...", "confianca": 0.0, "citacoes": ["PB-.."], "justificativa": "até 3 frases em português"}"""

USER_TMPL = """=== PLAYBOOK ===
{playbook}

=== RELATO DO CI ===
{relato}

Classifique a causa da falha seguindo o playbook. Responda só com o JSON."""


class AgenteLLM:
    nome = "llm"

    def __init__(self, cliente):
        self.cliente = cliente
        self.playbook = load_playbook()
        self.itens = playbook_items()

    def analisar(self, caso: dict) -> AgentResult:
        user = USER_TMPL.format(playbook=self.playbook, relato=caso["relato_ci"])
        try:
            resp = self.cliente.chat_json(SYSTEM, user, tarefa="diagnostico")
        except LLMError as e:
            return AgentResult(self.nome, INDETERMINADO, 0.0, [f"LLM indisponível/saída inválida: {e}"],
                               detalhes={"verificado": False, "problemas": [str(e)]})
        return self.verificar(resp)

    def verificar(self, resp: dict) -> AgentResult:
        problemas: list[str] = []
        causa = str(resp.get("causa", "")).strip().upper()
        if causa not in CAUSAS + [INDETERMINADO]:
            problemas.append(f"Causa fora do domínio: '{resp.get('causa')}'")
            causa = INDETERMINADO

        try:
            conf = min(max(float(resp.get("confianca", 0.5)), 0.0), 1.0)
        except (TypeError, ValueError):
            conf = 0.5

        citacoes = resp.get("citacoes") or []
        if isinstance(citacoes, str):
            citacoes = [citacoes]
        validas, inexistentes = [], []
        for c in citacoes:
            cid = str(c).strip().upper()[:5]
            (validas if cid in self.itens else inexistentes).append(cid if cid in self.itens else str(c))
        if inexistentes:
            problemas.append(f"Citações inexistentes no playbook (possível alucinação): {inexistentes}")
        if causa != INDETERMINADO:
            coerentes = [c for c in validas if self.itens[c]["causa"] == causa]
            if not coerentes:
                problemas.append(f"Nenhuma citação válida fundamenta {causa} (citou {validas or 'nada'})")

        verificado = not problemas
        explic = [f"Justificativa do LLM: {resp.get('justificativa', '(vazia)')}",
                  f"Citações: {', '.join(validas) or 'nenhuma válida'}",
                  "Verificação: OK" if verificado else "Verificação FALHOU: " + " | ".join(problemas)]
        return AgentResult(self.nome, causa, conf, explic,
                           detalhes={"verificado": verificado, "problemas": problemas,
                                     "citacoes": validas, "resposta_bruta": resp})
