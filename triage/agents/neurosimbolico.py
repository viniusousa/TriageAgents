"""Agente NEURO-SIMBÓLICO: o LLM extrai fatos estruturados do relato bruto do CI,
um validador simbólico verifica cada fato contra o texto (restrições de integridade)
e o MESMO motor de regras do agente simbólico faz a inferência sobre os fatos aceitos.

    relato bruto ──LLM──► fatos + evidências ──validador──► fatos aceitos ──motor de regras──► causa
                                                    └──► fatos rejeitados (viram "desconhecido")

Diferença para o agente de regras: este NÃO recebe metadados estruturados; parte do texto.
"""
from __future__ import annotations

import re

from ..llm_client import LLMError
from ..schema import FATOS, INDETERMINADO, TIPOS_ERRO, AgentResult
from .regras import decidir, forward_chaining

SYSTEM = """Você é um extrator de informações de logs de CI (Playwright).
Extraia do RELATO os fatos abaixo. Para cada fato, devolva o valor e um trecho LITERAL do relato
que comprova o valor (copie exatamente). Se o relato não tiver a informação, use null.

- tipo_erro: "timeout" | "assertion" | "seletor" | "rede" | null
    seletor = locator/elemento não encontrado; rede = ECONNREFUSED, net::ERR_*, HTTP 502/503;
    assertion = valor esperado diferente do recebido; timeout = tempo limite do teste excedido.
- passou_retry: true se o teste passou na reexecução (retry / "flaky"), false se falhou também no retry, null se não houve retry.
- commit_tocou_area: true se algum arquivo alterado no commit pertence à mesma área/página do teste que falhou, false se não, null se não há informação do commit.
- falha_em_lote: true se 3 ou mais testes falharam no mesmo build, false se não, null se não há resumo.

Responda APENAS com JSON no formato:
{"fatos": {"tipo_erro": {"valor": ..., "evidencia": "..."}, "passou_retry": {...}, "commit_tocou_area": {...}, "falha_em_lote": {...}}}"""

USER_TMPL = "=== RELATO DO CI ===\n{relato}\n\nExtraia os fatos. Responda só com o JSON."

# Assinaturas simbólicas usadas pelo validador
SIG = {
    "seletor": re.compile(r"element\(s\) not found|resolved to 0 elements", re.I),
    "rede": re.compile(r"ECONNREFUSED|ECONNRESET|ENOTFOUND|net::ERR_\w+|\b50[234]\b", re.I),
    "assertion": re.compile(r"Expected( string)?:|Received( string)?:", re.I),
    "timeout": re.compile(r"timeout of \d+ms exceeded|timed out \d+ms", re.I),
}
RE_FLAKY = re.compile(r"^\s*\d+ flaky\b|✓.*\(retry #\d+\)", re.M)
RE_RETRY_FALHOU = re.compile(r"✘.*\(retry #\d+\)", re.M)
RE_FAILED = re.compile(r"^\s*(\d+) failed\b", re.M)
RE_RESUMO = re.compile(r"^\s*\d+ (failed|passed|flaky)\b", re.M)
RE_TESTE = re.compile(r"›\s*([\w-]+)\.spec\.ts")
RE_ARQUIVO = re.compile(r"^\s+- (\S+)\s*$", re.M)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _bool(v):
    if isinstance(v, bool) or v is None:
        return v
    s = str(v).strip().lower()
    return {"true": True, "sim": True, "false": False, "nao": False, "não": False,
            "null": None, "none": None, "": None}.get(s, "INVALIDO")


def validar_fato(nome: str, valor, relato: str) -> tuple[bool, str]:
    """Restrições de integridade: o valor extraído é compatível com o texto?"""
    if valor is None:
        return True, "desconhecido"
    if nome == "tipo_erro":
        if valor not in TIPOS_ERRO:
            return False, f"valor fora do domínio ({valor})"
        if not SIG[valor].search(relato):
            return False, f"não há assinatura de '{valor}' no relato"
        if valor in ("timeout", "assertion") and SIG["seletor"].search(relato):
            return False, "relato tem 'element(s) not found' → precedência é 'seletor'"
        return True, "assinatura encontrada no relato"
    if nome == "passou_retry":
        if valor is True:
            return (bool(RE_FLAKY.search(relato)), "relato indica flaky/retry aprovado"
                    if RE_FLAKY.search(relato) else "relato não mostra retry aprovado")
        ok = bool(RE_RETRY_FALHOU.search(relato)) and not RE_FLAKY.search(relato)
        return ok, "retry também falhou" if ok else "relato não mostra retry reprovado"
    if nome == "falha_em_lote":
        if not RE_RESUMO.search(relato):
            return False, "relato sem resumo de execução"
        m = RE_FAILED.search(relato)
        n = int(m.group(1)) if m else 0
        esperado = n >= 3
        return (valor == esperado, f"resumo mostra {n} teste(s) falhando → falha_em_lote={esperado}")
    if nome == "commit_tocou_area":
        arquivos = RE_ARQUIVO.findall(relato)
        teste = RE_TESTE.search(relato)
        if not arquivos or not teste:
            return False, "relato não lista arquivos do commit"
        area = teste.group(1).lower()
        esperado = any(area in a.lower() for a in arquivos)
        return (valor == esperado,
                f"área '{area}' {'aparece' if esperado else 'não aparece'} nos arquivos alterados")
    return False, "fato desconhecido"


class AgenteNeuroSimbolico:
    nome = "neuro"

    def __init__(self, cliente):
        self.cliente = cliente

    def analisar(self, caso: dict) -> AgentResult:
        relato = caso["relato_ci"]
        try:
            resp = self.cliente.chat_json(SYSTEM, USER_TMPL.format(relato=relato), tarefa="extracao")
        except LLMError as e:
            return AgentResult(self.nome, INDETERMINADO, 0.0, [f"LLM indisponível/saída inválida: {e}"],
                               detalhes={"fatos_aceitos": {}, "rejeitados": {}})

        brutos = resp.get("fatos", resp) if isinstance(resp, dict) else {}
        aceitos, rejeitados, explic = {}, {}, []
        rel_norm = _norm(relato)
        for nome in FATOS:
            item = brutos.get(nome)
            if isinstance(item, dict):
                valor, evid = item.get("valor"), item.get("evidencia")
            else:
                valor, evid = item, None
            if nome != "tipo_erro":
                valor = _bool(valor)
            elif isinstance(valor, str):
                valor = valor.strip().lower() or None
                valor = None if valor in ("null", "none") else valor

            ok, motivo = (False, "valor inválido") if valor == "INVALIDO" else validar_fato(nome, valor, relato)
            literal = bool(evid) and _norm(str(evid)) in rel_norm
            if ok:
                aceitos[nome] = valor
                nota = "" if valor is None or literal else " (evidência citada não é literal, mas o valor foi confirmado)"
                explic.append(f"✔ {nome}={valor} — {motivo}{nota}")
            else:
                aceitos[nome] = None
                rejeitados[nome] = valor
                explic.append(f"✘ {nome}={valor} REJEITADO — {motivo} → tratado como desconhecido")

        saida = forward_chaining(aceitos)
        res = decidir(saida, self.nome)
        res.explicacao = ["Fatos extraídos pelo LLM e validados simbolicamente:"] + explic + \
                         ["Inferência do motor de regras:"] + res.explicacao
        res.detalhes = {"fatos_aceitos": aceitos, "rejeitados": rejeitados, "resposta_bruta": resp,
                        "rastro": saida["rastro"]}
        return res
