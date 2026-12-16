"""Clientes de LLM.

- OllamaClient: Llama local via Ollama (padrão). Temperatura 0 e seed fixa para reprodutibilidade.
  As respostas ficam em cache em .cache/llm/ (reexecuções ficam rápidas e idênticas).
- FakeLLMClient: SIMULADOR determinístico baseado em regex, só para testar o pipeline sem
  Ollama instalado. NÃO use os resultados dele no relatório.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from .schema import ROOT

CACHE_DIR = ROOT / ".cache" / "llm"


class LLMError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, model: str | None = None, host: str | None = None, usar_cache: bool = True,
                 timeout: int = 600):
        self.model = model or os.environ.get("OLLAMA_MODEL", "llama3.1:8b")
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host
        self.usar_cache = usar_cache
        self.timeout = timeout
        self.nome = f"ollama:{self.model}"

    def _cache_path(self, system: str, user: str) -> Path:
        h = hashlib.sha256(f"{self.model}\n{system}\n{user}".encode()).hexdigest()[:24]
        return CACHE_DIR / f"{h}.json"

    def chat_json(self, system: str, user: str, tarefa: str = "") -> dict:
        cache = self._cache_path(system, user)
        if self.usar_cache and cache.exists():
            return json.loads(cache.read_text(encoding="utf-8"))

        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "seed": 42},
        }
        ultimo_erro = None
        for _ in range(2):  # uma nova tentativa se a saída não for JSON válido
            try:
                req = urllib.request.Request(f"{self.host}/api/chat", data=json.dumps(payload).encode(),
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    corpo = json.loads(resp.read())
            except urllib.error.URLError as e:
                raise LLMError(
                    f"Não consegui falar com o Ollama em {self.host} ({e}). "
                    f"Ele está rodando? Rode 'ollama serve' e 'ollama pull {self.model}'.") from e
            conteudo = corpo.get("message", {}).get("content", "")
            try:
                dados = json.loads(conteudo)
                if isinstance(dados, dict):
                    if self.usar_cache:
                        CACHE_DIR.mkdir(parents=True, exist_ok=True)
                        cache.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
                    return dados
                ultimo_erro = f"JSON não é objeto: {conteudo[:200]}"
            except json.JSONDecodeError:
                ultimo_erro = f"Saída não é JSON: {conteudo[:200]}"
        raise LLMError(ultimo_erro)


class FakeLLMClient:
    """Simulador determinístico (regex) que imita as respostas esperadas do LLM.

    Serve apenas para testar o pipeline sem Ollama. Não "raciocina": aplica heurísticas fixas.
    """
    nome = "fake (simulador, sem LLM)"

    def chat_json(self, system: str, user: str, tarefa: str = "") -> dict:
        # Considera só o relato (o prompt de diagnóstico também traz o playbook)
        texto = user.split("=== RELATO DO CI ===", 1)[-1]
        if tarefa == "extracao":
            return self._extrair(texto)
        return self._diagnosticar(texto)

    @staticmethod
    def _extrair(t: str) -> dict:
        def achar(p):
            m = re.search(p, t, re.I | re.M)
            return m.group(0) if m else None

        fatos: dict[str, dict] = {}
        for valor, p in [("seletor", r"element\(s\) not found"), ("rede", r"ECONNREFUSED|net::ERR_\w+|\b503\b"),
                         ("assertion", r"Expected string: .+"), ("timeout", r"Test timeout of \d+ms exceeded")]:
            ev = achar(p)
            if ev:
                fatos["tipo_erro"] = {"valor": valor, "evidencia": ev}
                break
        else:
            fatos["tipo_erro"] = {"valor": None, "evidencia": None}

        ev = achar(r"^\s*\d+ flaky")
        if ev:
            fatos["passou_retry"] = {"valor": True, "evidencia": ev.strip()}
        else:
            ev = achar(r"✘.*\(retry #\d+\).*")
            fatos["passou_retry"] = {"valor": False if ev else None, "evidencia": ev.strip() if ev else None}

        m = re.search(r"^\s*(\d+) failed", t, re.M)
        resumo = re.search(r"^\s*\d+ (passed|flaky)", t, re.M)
        if m:
            fatos["falha_em_lote"] = {"valor": int(m.group(1)) >= 3, "evidencia": m.group(0).strip()}
        elif resumo:
            fatos["falha_em_lote"] = {"valor": False, "evidencia": resumo.group(0).strip()}
        else:
            fatos["falha_em_lote"] = {"valor": None, "evidencia": None}

        teste = re.search(r"›\s*([\w-]+)\.spec\.ts", t)
        arquivos = re.findall(r"^\s+- (\S+)$", t, re.M)
        if "indisponíve" in t or not teste or not arquivos:
            fatos["commit_tocou_area"] = {"valor": None, "evidencia": None}
        else:
            area = teste.group(1).lower()
            toca = [a for a in arquivos if area in a.lower()]
            fatos["commit_tocou_area"] = {"valor": bool(toca), "evidencia": (toca or arquivos)[0]}
        return {"fatos": fatos}

    def _diagnosticar(self, t: str) -> dict:
        f = {k: v["valor"] for k, v in self._extrair(t)["fatos"].items()}
        if f["tipo_erro"] is None:
            return {"causa": "INDETERMINADO", "confianca": 0.3, "citacoes": ["PB-10"],
                    "justificativa": "Log truncado; dados insuficientes."}
        if f["tipo_erro"] == "rede":
            if f["falha_em_lote"]:
                return {"causa": "AMBIENTE", "confianca": 0.8, "citacoes": ["PB-01", "PB-02"],
                        "justificativa": "Erro de rede atingindo vários testes."}
            return {"causa": "AMBIENTE", "confianca": 0.6, "citacoes": ["PB-01"],
                    "justificativa": "Erro de rede."}
        if f["tipo_erro"] == "seletor":
            if f["falha_em_lote"] and f["commit_tocou_area"] is False:
                return {"causa": "AMBIENTE", "confianca": 0.6, "citacoes": ["PB-02"],
                        "justificativa": "Vários testes falharam sem commit na área."}
            return {"causa": "TESTE_QUEBRADO", "confianca": 0.8, "citacoes": ["PB-03"],
                    "justificativa": "Locator não encontrado após mudança de interface."}
        if f["passou_retry"]:
            return {"causa": "FLAKY", "confianca": 0.8, "citacoes": ["PB-05", "PB-07"],
                    "justificativa": "Falha intermitente que passou no retry."}
        if f["tipo_erro"] == "assertion":
            return {"causa": "BUG_REAL", "confianca": 0.7, "citacoes": ["PB-04"],
                    "justificativa": "Asserção falhando de forma determinística."}
        return {"causa": "INDETERMINADO", "confianca": 0.3, "citacoes": ["PB-10"],
                "justificativa": "Sem padrão claro."}


def criar_cliente(tipo: str = "ollama", modelo: str | None = None, usar_cache: bool = True):
    if tipo == "fake":
        return FakeLLMClient()
    return OllamaClient(model=modelo, usar_cache=usar_cache)
