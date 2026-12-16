"""Interface web da demo (Streamlit).  Rode com:  streamlit run app.py

Abas:
  1. Triagem             — um caso: entradas, os 4 agentes, o coordenador e o gabarito.
  2. Experimentos        — os 12 casos, teste de ablação e cada agente sozinho.
  3. Base de conhecimento — playbook, regras do motor, Rede Bayesiana e política do coordenador.
"""
import pandas as pd
import streamlit as st

import run_experiments as rx
from triage.agents.bayes import C as CAUSAS_BAYES
from triage.agents.bayes import CPTS, PRIORI, ROTULO_NO
from triage.agents.regras import PRIORIDADE, REGRAS
from triage.coordinator import LIMIAR_SEGURANCA, PESOS, coordenar
from triage.pipeline import NOMES, TODOS, TriageAgents
from triage.schema import ACOES, INDETERMINADO, load_cases, playbook_items

st.set_page_config(page_title="TriageAgents", page_icon="🧪", layout="wide")

COR = {"BUG_REAL": "red", "TESTE_QUEBRADO": "violet", "FLAKY": "blue", "AMBIENTE": "green",
       INDETERMINADO: "gray"}
FUNDO = {"BUG_REAL": "#fde2e2", "TESTE_QUEBRADO": "#ede4fb", "FLAKY": "#dfeafc", "AMBIENTE": "#ddf3e4",
         INDETERMINADO: "#eeeeee"}
TIPO = {"facil": "Fácil", "ambiguo": "Ambíguo", "faltante": "Dados faltantes", "conflito": "Conflito"}
ENTRADA = {"regras": "metadados", "bayes": "metadados", "llm": "relato bruto", "neuro": "relato bruto"}
COMO = {"regras": "Encadeamento progressivo sobre os fatos (R01–R10)",
        "bayes": "Naive Bayes (pgmpy); dado faltante é marginalizado",
        "llm": "Llama lê o log + o playbook e cita os itens",
        "neuro": "Llama extrai fatos → validador simbólico → motor de regras"}


def badge(causa: str) -> None:
    st.badge(causa, color=COR.get(causa, "gray"))


def cor_celula(v):
    return f"background-color: {FUNDO[v]}" if v in FUNDO else ""


@st.cache_resource
def sistema(llm: str, modelo: str):
    return TriageAgents(llm, modelo or None)


casos = {c["id"]: c for c in load_cases()}

# ---------------------------------------------------------------------------
# Barra lateral
# ---------------------------------------------------------------------------
with st.sidebar:
    st.title("🧪 TriageAgents")
    st.caption("Sistema multiagente híbrido e explicável para triagem de falhas em testes E2E")
    cid = st.selectbox("Caso", list(casos), index=list(casos).index("caso11"),
                       format_func=lambda k: f"{k[4:]} · {TIPO[casos[k]['tipo']]} · {casos[k]['titulo']}")
    llm = st.radio("LLM", ["ollama", "fake"],
                   format_func=lambda x: "Llama (Ollama)" if x == "ollama" else "Simulador (sem LLM)")
    modelo = st.text_input("Modelo do Ollama", "llama3.1:8b", disabled=llm != "ollama")
    mostrar_gabarito = st.toggle("Mostrar gabarito", value=False)
    if llm == "fake":
        st.warning("Simulador por regex: só para testar o pipeline. Não use os números no relatório.")
    st.caption(f"Backend: `{sistema(llm, modelo).cliente.nome}`")

aba_triagem, aba_exp, aba_conh = st.tabs(["🔎 Triagem de um caso", "📊 Experimentos", "📖 Base de conhecimento"])

# ---------------------------------------------------------------------------
# 1. Triagem
# ---------------------------------------------------------------------------
with aba_triagem:
    caso = casos[cid]
    st.header(caso["titulo"])
    st.badge(TIPO[caso["tipo"]], color="orange" if caso["tipo"] == "conflito" else "gray")
    st.write(caso["descricao"])

    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("Relato do CI")
        st.caption("Entrada do **LLM** e do **neuro-simbólico** (texto bruto)")
        st.code(caso["relato_ci"], language="text", height=380)
    with c2:
        st.subheader("Metadados estruturados")
        st.caption("Entrada das **regras** e da **Rede Bayesiana** (o que o painel do CI exportou)")
        meta = pd.DataFrame([{"campo": k, "valor": "⚠ desconhecido" if v is None else str(v)}
                             for k, v in caso["metadados"].items()])
        st.dataframe(meta, hide_index=True, width="stretch",
                     column_config={"campo": st.column_config.TextColumn(width="medium")})
        faltando = [k for k, v in caso["metadados"].items() if v is None]
        if faltando:
            st.warning("Dados faltantes: " + ", ".join(faltando))

    chave = ("decisao", cid, llm, modelo)
    if st.button("▶ Triar falha", type="primary", width="stretch"):
        with st.spinner("Consultando os quatro agentes..."):
            st.session_state[chave] = sistema(llm, modelo).triar(caso)

    d = st.session_state.get(chave)
    if d is None:
        st.info("Clique em **Triar falha** para rodar os quatro agentes e o coordenador.")
    else:
        st.divider()
        st.subheader("Os quatro agentes")
        linhas = [TODOS[:2], TODOS[2:]]
        for par in linhas:
            cols = st.columns(2)
            for col, nome in zip(cols, par):
                r = d.agentes[nome]
                with col, st.container(border=True):
                    t1, t2 = st.columns([3, 2])
                    t1.markdown(f"#### {NOMES[nome]}")
                    with t2:
                        badge(r.causa)
                    st.caption(f"{COMO[nome]} · lê o **{ENTRADA[nome]}**")
                    st.progress(min(max(r.confianca, 0.0), 1.0), text=f"confiança {r.confianca:.2f}")

                    if nome == "bayes" and r.probabilidades:
                        probs = pd.DataFrame({"causa": list(r.probabilidades),
                                              "P(causa | evidências)": list(r.probabilidades.values())})
                        st.bar_chart(probs, x="causa", y="P(causa | evidências)", horizontal=True, height=170)
                    if nome == "llm":
                        ok = r.detalhes.get("verificado", False)
                        cits = ", ".join(r.detalhes.get("citacoes", [])) or "nenhuma"
                        (st.success if ok else st.error)(
                            f"Citações: **{cits}** · verificação {'OK' if ok else 'FALHOU (peso reduzido)'}")

                    with st.expander("Explicação", expanded=True):
                        for linha in r.explicacao:
                            if linha.startswith("✘"):
                                st.markdown(f":red[{linha}]")
                            elif linha.startswith("✔"):
                                st.markdown(f":green[{linha}]")
                            else:
                                st.markdown(f"- {linha}")

        st.divider()
        st.subheader("Coordenador")
        if d.conflito:
            st.warning(f"⚠ **Conflito entre agentes:** {d.resumo_conflito}")
        passos = [("consenso", "1 · Consenso", "Todos os agentes que concluíram concordam."),
                  ("seguranca", "2 · Segurança",
                   f"“Na dúvida, não esconder bug”: P(BUG_REAL) ≥ {LIMIAR_SEGURANCA:.2f} na Rede Bayesiana, "
                   "ou regras/neuro concluíram BUG_REAL."),
                  ("voto", "3 · Voto ponderado",
                   "Regras 1,0 · neuro 1,0 · LLM 0,8 (0,4 se a citação falhar) · Bayes distribui 1,0.")]
        cols = st.columns(3)
        for col, (crit, titulo, texto) in zip(cols, passos):
            with col, st.container(border=True):
                usado = d.criterio == crit
                st.markdown(f"**{'✅ ' if usado else ''}{titulo}**" if usado else f":gray[{titulo}]")
                st.caption(texto)
        if d.criterio == "sem_dados":
            st.info("Nenhum agente concluiu nada → revisão humana (PB-10).")
        for linha in d.justificativa:
            st.write(linha)

        cp, cd = st.columns([2, 3])
        with cp:
            st.caption("Placar do voto ponderado (sempre calculado, para transparência)")
            st.bar_chart(pd.DataFrame({"causa": list(d.placar), "pontos": list(d.placar.values())}),
                         x="causa", y="pontos", horizontal=True, height=180)
        with cd:
            st.markdown("#### Decisão final")
            badge(d.causa)
            st.markdown(f"**Ação:** {d.acao}  \n**Critério:** {d.criterio} · **confiança** {d.confianca:.2f}")

        if mostrar_gabarito:
            g = caso["gabarito"]
            acertou = g["causa"] == d.causa
            (st.success if acertou else st.error)(
                f"**Gabarito {'✅' if acertou else '❌'}: {g['causa']}** — {g['explicacao']}  \n"
                f"Fonte: {', '.join(g['fonte'])}")

# ---------------------------------------------------------------------------
# 2. Experimentos
# ---------------------------------------------------------------------------
with aba_exp:
    st.header("Experimentos com os 12 casos")
    st.caption("Cada agente roda uma vez por caso; a ablação só muda quais agentes entram no coordenador. "
               "Com o cache do Llama, a execução leva poucos segundos.")
    chave_exp = ("experimento", llm, modelo)
    if st.button("▶ Rodar os 12 casos", type="primary"):
        with st.spinner("Rodando os quatro agentes nos 12 casos..."):
            s = sistema(llm, modelo)
            lista = list(casos.values())
            st.session_state[chave_exp] = (lista, {c["id"]: s.rodar_agentes(c) for c in lista})

    if chave_exp not in st.session_state:
        st.info("Clique em **Rodar os 12 casos** para gerar a tabela de resultados e o teste de ablação.")
    else:
        lista, brutos = st.session_state[chave_exp]
        ablacao, por_caso = {}, []
        for nome_cfg, ativos in rx.CONFIGS.items():
            linhas = []
            for c in lista:
                dd = coordenar({a: brutos[c["id"]][a] for a in ativos})
                linhas.append({"caso": c["id"], "tipo": c["tipo"], "gabarito": c["gabarito"]["causa"],
                               "final": dd.causa, "criterio": dd.criterio, "conflito": dd.conflito})
                if nome_cfg == "Completo":
                    por_caso.append({"Caso": c["id"][4:], "Tipo": TIPO[c["tipo"]],
                                     "Gabarito": c["gabarito"]["causa"],
                                     **{NOMES[a]: brutos[c["id"]][a].causa for a in TODOS},
                                     "Final": dd.causa, "Critério": dd.criterio,
                                     "OK": "✅" if dd.causa == c["gabarito"]["causa"] else "❌"})
            ablacao[nome_cfg] = rx.metricas(linhas)

        comp = ablacao["Completo"]
        m = st.columns(4)
        m[0].metric("Acertos (sistema completo)", f"{comp['acertos']}/{comp['n']}")
        m[1].metric("Bugs escondidos", comp["bugs_escondidos"])
        m[2].metric("Alarmes falsos", comp["alarmes_falsos"])
        m[3].metric("Casos com conflito", comp["conflitos"])

        st.subheader("Resultado por caso (sistema completo)")
        df = pd.DataFrame(por_caso)
        cols_causa = ["Gabarito", *[NOMES[a] for a in TODOS], "Final"]
        st.dataframe(df.style.map(cor_celula, subset=cols_causa), hide_index=True, width="stretch",
                     height=35 * (len(df) + 1) + 4)

        ca, cb = st.columns([3, 2])
        with ca:
            st.subheader("Teste de ablação")
            ab = pd.DataFrame([{"Configuração": k, "Acertos": f"{v['acertos']}/{v['n']}",
                                "Acurácia": f"{v['acuracia']:.0%}", "Bugs escondidos": v["bugs_escondidos"],
                                "Alarmes falsos": v["alarmes_falsos"], "Indeterminados": v["indeterminados"],
                                "Conflitos": v["conflitos"]} for k, v in ablacao.items()])
            st.dataframe(ab, hide_index=True, width="stretch")
            st.caption("*Bug escondido*: gabarito BUG_REAL, mas a decisão foi FLAKY ou AMBIENTE. "
                       "*Alarme falso*: decisão BUG_REAL sem ser bug.")
        with cb:
            st.subheader("Cada agente sozinho")
            so = pd.DataFrame([{"Agente": NOMES[a],
                                "Acertos": sum(brutos[c["id"]][a].causa == c["gabarito"]["causa"] for c in lista),
                                "Indeterminados": sum(brutos[c["id"]][a].causa == INDETERMINADO for c in lista)}
                               for a in TODOS])
            st.bar_chart(so, x="Agente", y=["Acertos", "Indeterminados"], horizontal=True, height=220,
                         stack=False)
            st.dataframe(so.assign(Acertos=so["Acertos"].map(lambda v: f"{v}/{len(lista)}")),
                         hide_index=True, width="stretch")

        st.subheader("Verificação das saídas do LLM")
        falhas = [c["id"] for c in lista if not brutos[c["id"]]["llm"].detalhes.get("verificado", False)]
        rej = {c["id"]: brutos[c["id"]]["neuro"].detalhes.get("rejeitados", {}) for c in lista}
        rej = {k: v for k, v in rej.items() if v}
        v1, v2 = st.columns(2)
        v1.metric("Respostas do LLM com citação inválida ou incoerente", f"{len(falhas)}/{len(lista)}")
        v2.metric("Casos com fatos do Llama rejeitados pelo validador", f"{len(rej)}/{len(lista)}")
        if rej:
            st.dataframe(pd.DataFrame([{"Caso": k[4:], "Fatos rejeitados (valor que o Llama extraiu)":
                                        ", ".join(f"{f}={v}" for f, v in r.items())} for k, r in rej.items()]),
                         hide_index=True, width="stretch")

# ---------------------------------------------------------------------------
# 3. Base de conhecimento
# ---------------------------------------------------------------------------
with aba_conh:
    st.header("Base de conhecimento")
    k1, k2, k3, k4 = st.tabs(["Playbook (PB-01…PB-10)", "Regras do motor (R01…R10)", "Rede Bayesiana",
                              "Coordenador"])
    with k1:
        st.caption("Protocolo fictício e educacional, fundamentado em Luo et al. (FSE 2014), Haben et al. "
                   "(ASE 2024) e na documentação do Playwright. **[regra]** vira regra no motor; "
                   "**[orientação]** é julgamento sob incerteza (peso para a Rede Bayesiana e o LLM).")
        for pid, it in playbook_items().items():
            with st.container(border=True):
                a, b = st.columns([1, 5])
                with a:
                    st.markdown(f"**{pid}**")
                    badge(it["causa"])
                    st.caption(f"[{it['tipo']}]")
                b.markdown(it["texto"])
    with k2:
        st.caption("Forward chaining até o ponto fixo. Fato desconhecido bloqueia a regra. Se duas causas "
                   "disparam, vence a prioridade " + " > ".join(sorted(PRIORIDADE, key=PRIORIDADE.get, reverse=True)) + ".")
        fmt = lambda v: {True: "sim", False: "não"}.get(v, v) if isinstance(v, bool) else v  # noqa: E731
        st.dataframe(pd.DataFrame([{
            "ID": r.id, "Se": " ∧ ".join(f"{f} = {fmt(v)}" for f, v in r.se),
            "Então": f"{r.entao[0]} = {fmt(r.entao[1])}", "Tipo": "conclusão" if r.entao[0] == "causa" else "fato intermediário",
            "Fonte": r.fonte} for r in REGRAS]), hide_index=True, width="stretch", height=35 * 11 + 4)
    with k3:
        st.caption("Estrutura Naive Bayes: Causa → {tipo de erro, passou no retry, commit na área, falha em lote, "
                   "histórico}. Probabilidades definidas pelo autor, inspiradas em [Luo14] e [Haben24].")
        st.markdown("**P(Causa)** (a priori)")
        st.dataframe(pd.DataFrame([PRIORI], columns=CAUSAS_BAYES, index=["P(causa)"]), width="stretch")
        cols = st.columns(2)
        for i, (no, (estados, tabela)) in enumerate(CPTS.items()):
            with cols[i % 2]:
                st.markdown(f"**P({ROTULO_NO[no]} | Causa)**")
                st.dataframe(pd.DataFrame(tabela, columns=CAUSAS_BAYES, index=estados), width="stretch")
    with k4:
        st.markdown(f"""
1. **Consenso**: todos os agentes que concluíram algo concordam → essa é a decisão.
2. **Segurança** (*na dúvida, não esconder bug*, PB-08 / Haben et al. 2024): se a Rede Bayesiana dá
   P(BUG_REAL) ≥ **{LIMIAR_SEGURANCA:.2f}**, ou um agente simbólico (regras/neuro) concluiu BUG_REAL → BUG_REAL.
   O LLM sozinho **não** aciona esta regra.
3. **Voto ponderado**: pesos {", ".join(f"{NOMES[k]} {v:.1f}" for k, v in PESOS.items())}
   (o LLM vale metade se a verificação de citações falhar; a Rede Bayesiana distribui o peso pelas probabilidades).

Se nenhum agente concluiu nada → **INDETERMINADO** → {ACOES[INDETERMINADO].lower()} (PB-10).
""")
