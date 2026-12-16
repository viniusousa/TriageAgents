"""Testes rápidos (não precisam do Ollama). Rode com: python -m pytest -q"""
from triage.agents.bayes import AgenteBayes
from triage.agents.llm_agent import AgenteLLM
from triage.agents.neurosimbolico import validar_fato
from triage.agents.regras import AgenteRegras, forward_chaining
from triage.coordinator import coordenar
from triage.llm_client import FakeLLMClient
from triage.schema import load_case, load_cases, playbook_items


def test_base_de_casos():
    casos = load_cases()
    assert len(casos) >= 10
    tipos = {c["tipo"] for c in casos}
    assert {"facil", "ambiguo", "faltante", "conflito"} <= tipos
    assert all(c["gabarito"]["fonte"] for c in casos)


def test_regras_rastro_e_dados_faltantes():
    r = forward_chaining({"tipo_erro": "assertion", "passou_retry": False,
                          "commit_tocou_area": True, "falha_em_lote": False})
    assert ("BUG_REAL", "R08") in r["causas"]
    res = AgenteRegras().analisar(load_case("caso09"))
    assert res.causa == "INDETERMINADO"
    assert any("commit_tocou_area" in linha for linha in res.explicacao)


def test_bayes_probabilidades_validas():
    res = AgenteBayes().analisar(load_case("caso11"))
    assert abs(sum(res.probabilidades.values()) - 1) < 1e-6
    assert res.causa == "BUG_REAL"


def test_validador_rejeita_fato_errado():
    relato = load_case("caso02")["relato_ci"]
    ok, _ = validar_fato("tipo_erro", "timeout", relato)       # tem "Timed out", mas é seletor
    assert not ok
    ok, _ = validar_fato("tipo_erro", "seletor", relato)
    assert ok
    ok, _ = validar_fato("falha_em_lote", True, relato)         # só 1 teste falhou
    assert not ok


def test_llm_citacao_inexistente_e_detectada():
    ag = AgenteLLM(FakeLLMClient())
    res = ag.verificar({"causa": "FLAKY", "confianca": 0.9, "citacoes": ["PB-99"], "justificativa": "x"})
    assert not res.detalhes["verificado"]
    res = ag.verificar({"causa": "FLAKY", "confianca": 0.9, "citacoes": ["PB-04"], "justificativa": "x"})
    assert not res.detalhes["verificado"]                     # PB-04 fala de BUG_REAL, não de FLAKY
    assert "PB-05" in playbook_items()


def test_coordenador_regra_de_seguranca_no_caso_demo():
    caso = load_case("caso11")
    d = coordenar({"regras": AgenteRegras().analisar(caso), "bayes": AgenteBayes().analisar(caso)})
    assert d.conflito and d.criterio == "seguranca" and d.causa == "BUG_REAL"
