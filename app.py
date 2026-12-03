import html
import streamlit as st
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from st_copy_to_clipboard import st_copy_to_clipboard
from datetime import datetime, date

# ==========================================
# 1. CONFIGURAÇÕES E CONEXÃO
# ==========================================
LINK_PLANILHA = "https://docs.google.com/spreadsheets/d/1_xQuUAsP5klPeats3lqiSnZx54vzAZHYsoVBg4cnMpQ/edit?usp=sharing"
ENDERECO_SALAO = "Rua João Vieira Nunes, 284, Parque Jataí, Votorantim/SP - CEP 18117-220"
HORARIO_PADRAO = "Sábado às 18:30"  # usado só se a aba "config" da planilha não existir
DIAS_SEMANA = ["Domingo", "Segunda-feira", "Terça-feira", "Quarta-feira",
               "Quinta-feira", "Sexta-feira", "Sábado"]
LINK_MAPS = "https://maps.app.goo.gl/36kLuQvSyK1norNm6"

# Senha pode ficar no secrets.toml (senha_admin = "..."). Sem isso, continua "1234".
SENHA_ADMIN = str(st.secrets.get("senha_admin", "1234"))

st.set_page_config(page_title="Oradores Parque Jataí", page_icon="🏛️",
                   layout="wide", initial_sidebar_state="collapsed")

def formatar_data_br(data_iso):
    try:
        return datetime.strptime(str(data_iso).split('T')[0], "%Y-%m-%d").strftime("%d/%m/%Y")
    except:
        return str(data_iso)

@st.cache_resource
def get_gc_client():
    scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
    if "gcp_service_account" in st.secrets:
        creds_dict = dict(st.secrets["gcp_service_account"])
        creds_dict["private_key"] = creds_dict["private_key"].replace("\\n", "\n")
        creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
    else:
        creds = ServiceAccountCredentials.from_json_keyfile_name("credentials.json", scope)
    return gspread.authorize(creds)

@st.cache_data(ttl=60)
def carregar_dados():
    client = get_gc_client()
    sh = client.open_by_url(LINK_PLANILHA)
    temas_raw = sh.worksheet("temas").get_all_records()
    lista_temas = [f"{t.get('numero')} - {t.get('titulo')}" for t in temas_raw]
    mapa_temas = {str(t.get('numero')): t.get('titulo') for t in temas_raw}
    try:
        cfg = {str(r.get('chave')): str(r.get('valor'))
               for r in sh.worksheet("config").get_all_records()}
    except gspread.exceptions.WorksheetNotFound:
        cfg = {}
    return {
        "horario": cfg.get("horario_reuniao") or HORARIO_PADRAO,
        "oradores": sh.worksheet("oradores").get_all_records(),
        "mapa_temas": mapa_temas,
        "lista_temas": lista_temas,
        "historico": sh.worksheet("historico").get_all_records(),
        "bloqueios": sh.worksheet("bloqueios").get_all_records()
    }

if 'db' not in st.session_state:
    with st.spinner("Carregando dados..."):
        st.session_state['db'] = carregar_dados()
db = st.session_state['db']

def acao_planilha(aba, tipo, dados=None, linha=None, msg=None):
    try:
        with st.spinner("Salvando..."):
            client = get_gc_client()
            sh = client.open_by_url(LINK_PLANILHA)
            ws = sh.worksheet(aba)
            if tipo == "add": ws.append_row(dados)
            elif tipo == "del": ws.delete_rows(linha)
            elif tipo == "upd": ws.update(f"A{linha}:C{linha}", [dados])
            st.cache_data.clear()
            st.session_state['db'] = carregar_dados()
        if msg: st.toast(msg, icon="✅")
        return True
    except Exception as e:
        st.error(f"Erro: {e}")
        return False

def salvar_horario(texto):
    """Grava o horário na aba 'config' (cria a aba se não existir)."""
    try:
        with st.spinner("Salvando..."):
            sh = get_gc_client().open_by_url(LINK_PLANILHA)
            try:
                ws = sh.worksheet("config")
            except gspread.exceptions.WorksheetNotFound:
                ws = sh.add_worksheet(title="config", rows=10, cols=2)
            ws.update(range_name="A1:B2", values=[["chave", "valor"], ["horario_reuniao", texto]])
            st.cache_data.clear()
            st.session_state['db'] = carregar_dados()
        st.toast("Horário atualizado!", icon="✅")
        return True
    except Exception as e:
        st.error(f"Erro: {e}")
        return False

def temas_do_orador(orador):
    """Devolve [(numero, titulo), ...] em ordem numérica."""
    ids_raw = str(orador.get('temas_ids', '')).replace('.', ',').split(',')
    ids = sorted({t.strip() for t in ids_raw if t.strip().isdigit()}, key=int)
    return [(i, db['mapa_temas'].get(i, '???')) for i in ids]

# ==========================================
# 2. ESTILO
# ==========================================
st.markdown("""
<style>
    :root{
        --bg:#0E1117; --surf:#1C1E26; --bd:#2E3340;
        --txt:#E9ECF1; --mut:#9AA3B2; --acc:#5D9CEC;
    }
    .stApp { background-color: var(--bg); color: var(--txt); }
    .block-container { padding-top: 2.2rem; max-width: 1100px; }

    /* Botões e Iframe (copiar) com o mesmo visual */
    .stButton button, a[data-testid="stLinkButton"], iframe {
        background-color: #262730 !important;
        border: 1px solid var(--bd) !important;
        border-radius: 10px !important;
        height: 42px !important;
        margin: 0 !important;
    }
    .stButton button, a[data-testid="stLinkButton"] {
        color: var(--txt) !important;
        font-weight: 600 !important;
        width: 100% !important;
        display: flex !important;
        align-items: center;
        justify-content: center;
        transition: background-color .15s, border-color .15s;
    }
    .stButton button:hover, a[data-testid="stLinkButton"]:hover {
        background-color: #2F313D !important;
        border-color: var(--acc) !important;
        color: #FFF !important;
    }
    iframe { width: 100% !important; background-color: transparent !important; }

    /* Caixa de endereço */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 14px !important;
        border-color: var(--bd) !important;
        background: linear-gradient(180deg,#1B1E27,#15171E);
    }
    .salao-titulo { font-size: 1.05rem; font-weight: 700; color: var(--txt); letter-spacing:.2px; }

    /* Cartão do orador */
    .item-box {
        border: 1px solid var(--bd);
        border-left: 3px solid var(--acc);
        border-radius: 12px;
        margin-bottom: 10px;
        background: linear-gradient(180deg,#1F222C,#191C24);
        overflow: hidden;
        transition: transform .12s, border-color .12s;
    }
    .item-box:hover { transform: translateY(-1px); border-color:#3E4557; border-left-color:#7FB2F0; }
    .item-header {
        display:flex; align-items:center; justify-content:space-between; gap:10px;
        padding: 10px 14px; font-weight: 700; font-size:.95rem;
        color: var(--acc); letter-spacing:.3px;
    }
    .cargo-tag {
        font-size:.68rem; font-weight:600; color: var(--mut);
        background:#2B3040; border:1px solid var(--bd);
        padding:2px 9px; border-radius:999px; white-space:nowrap;
    }
    .item-body { padding: 0 14px 12px; display:flex; flex-wrap:wrap; gap:6px; }
    .tema-chip {
        font-size:.78rem; color:#C9D2E0; background:#262A36;
        border:1px solid var(--bd); border-radius:8px; padding:4px 9px; line-height:1.35;
    }
    .tema-chip b { color: var(--acc); font-weight:700; }
    .sem-tema { font-size:.78rem; color:#6B7383; font-style:italic; padding:0 14px 12px; }

    /* Linhas da área admin */
    .linha-item { padding:6px 0; font-size:.92rem; color:#D5DBE5; }

    /* Abas */
    .stTabs [data-baseweb="tab-list"] { gap: 4px; }
    .stTabs [data-baseweb="tab"] { border-radius: 8px 8px 0 0; }
</style>
""", unsafe_allow_html=True)

# ==========================================
# 3. INTERFACES
# ==========================================
def mural():
    with st.container(border=True):
        st.markdown('<div class="salao-titulo">🏛️ Salão do Reino — Parque Jataí</div>', unsafe_allow_html=True)
        horario = db.get('horario', HORARIO_PADRAO)
        st.caption(f"📍 {ENDERECO_SALAO}  |  🕒 {horario}")

        c1, c2 = st.columns(2, gap="small")
        with c1:
            st.link_button("📍 MAPS", LINK_MAPS)
        with c2:
            texto_copia = f"🏛️ *Salão Jataí*\n📍 {ENDERECO_SALAO}\n🕒 {horario}\n🗺️ {LINK_MAPS}"
            st_copy_to_clipboard(texto_copia, "📋 COPIAR ENDEREÇO")

    oradores = [o for o in db.get('oradores', [])
                if str(o.get('nome', '')).strip() and str(o.get('nome')).upper() != "NONE"]

    st.write("### 🗣️ Oradores")
    busca = st.text_input("busca", placeholder="🔎 Buscar por nome ou tema...",
                          label_visibility="collapsed").strip().lower()

    visiveis = []
    for o in oradores:
        temas = temas_do_orador(o)
        alvo = f"{o.get('nome','')} {' '.join(f'{n} {t}' for n, t in temas)}".lower()
        if not busca or busca in alvo:
            visiveis.append((o, temas))

    st.caption(f"{len(visiveis)} de {len(oradores)} orador(es)")

    if not visiveis:
        st.info("Nenhum orador encontrado para essa busca.")

    for o, temas in visiveis:
        nome = html.escape(str(o.get('nome', '')).upper())
        cargo = html.escape(str(o.get('cargo', '')).strip())
        tag = f'<span class="cargo-tag">{cargo}</span>' if cargo else ''
        if temas:
            chips = "".join(
                f'<span class="tema-chip"><b>{html.escape(n)}</b> · {html.escape(str(t))}</span>'
                for n, t in temas)
            corpo = f'<div class="item-body">{chips}</div>'
        else:
            corpo = '<div class="sem-tema">Nenhum tema cadastrado</div>'
        st.markdown(
            f'<div class="item-box"><div class="item-header"><span>👤 {nome}</span>{tag}</div>{corpo}</div>',
            unsafe_allow_html=True)

def area_admin():
    st.title("🔒 Gestão Interna")
    c1, c2 = st.columns(2)
    if c1.button("⬅️ Sair"):
        st.session_state['logado'] = False; st.rerun()
    if c2.button("🔄 Atualizar"):
        st.cache_data.clear(); st.session_state['db'] = carregar_dados()
        st.toast("Dados atualizados", icon="🔄"); st.rerun()

    t1, t2, t3, t4 = st.tabs(["👥 Oradores", "🚫 Bloqueios", "📜 Histórico", "🕒 Reunião"])

    # ---------- DIA E HORÁRIO DA REUNIÃO ----------
    with t4:
        atual = db.get('horario', HORARIO_PADRAO)
        st.info(f"Atual: **{atual}**")
        dia_atual, _, hora_atual = atual.partition(" às ")
        try:
            hora_padrao = datetime.strptime(hora_atual.strip(), "%H:%M").time()
        except ValueError:
            hora_padrao = datetime.strptime("18:30", "%H:%M").time()
        with st.form("f_horario"):
            dia = st.selectbox("Dia da semana", DIAS_SEMANA,
                               index=DIAS_SEMANA.index(dia_atual) if dia_atual in DIAS_SEMANA else 6)
            hora = st.time_input("Horário", value=hora_padrao, step=300)
            if st.form_submit_button("💾 Salvar Dia e Horário"):
                if salvar_horario(f"{dia} às {hora.strftime('%H:%M')}"):
                    st.rerun()

    # ---------- ORADORES ----------
    with t1:
        if 'edit_idx' not in st.session_state: st.session_state['edit_idx'] = None
        ex = st.session_state['edit_idx']

        if ex is not None:
            ca, cb = st.columns([4, 1])
            ca.info(f"✏️ Editando: **{db['oradores'][ex].get('nome')}**")
            if cb.button("✖️ Cancelar"):
                st.session_state['edit_idx'] = None; st.rerun()

        with st.form("f_or"):
            n = st.text_input("Nome", value=str(db['oradores'][ex]['nome']) if ex is not None else "",
                              key=f"n_{ex}")
            cargos = ["Ancião", "Servo Ministerial"]
            atual = str(db['oradores'][ex].get('cargo', '')) if ex is not None else ""
            c = st.selectbox("Cargo", cargos,
                             index=cargos.index(atual) if atual in cargos else 0, key=f"c_{ex}")
            def_t = [f"{num} - {tit}" for num, tit in temas_do_orador(db['oradores'][ex])
                     if num in db['mapa_temas']] if ex is not None else []
            sel_t = st.multiselect("Temas", options=db['lista_temas'], default=def_t, key=f"t_{ex}")
            ids_finais = ", ".join([x.split(" - ")[0] for x in sel_t])
            if st.form_submit_button("💾 Salvar Orador" if ex is None else "💾 Salvar Alterações"):
                if not n.strip():
                    st.warning("Informe o nome do orador.")
                elif acao_planilha("oradores", "add" if ex is None else "upd",
                                   [n.strip(), c, ids_finais], linha=None if ex is None else ex + 2,
                                   msg="Orador salvo!"):
                    st.session_state['edit_idx'] = None; st.rerun()

        st.divider()
        filtro = st.text_input("filtro_or", placeholder="🔎 Filtrar lista...",
                               label_visibility="collapsed").strip().lower()
        for i, o in enumerate(db.get('oradores', [])):
            nome = str(o.get('nome', ''))
            if filtro and filtro not in nome.lower(): continue
            col_t, col_e, col_d = st.columns([6, 1, 1])
            col_t.markdown(f'<div class="linha-item">👤 {html.escape(nome)} '
                           f'<span style="color:#6B7383">· {len(temas_do_orador(o))} tema(s)</span></div>',
                           unsafe_allow_html=True)
            if col_e.button("📝", key=f"e{i}", help="Editar"):
                st.session_state['edit_idx'] = i; st.rerun()
            with col_d.popover("🗑️", help="Excluir"):
                st.write(f"Excluir **{nome}**?")
                if st.button("Sim, excluir", key=f"cd{i}", type="primary"):
                    if acao_planilha("oradores", "del", linha=i + 2, msg="Orador excluído"):
                        st.session_state['edit_idx'] = None; st.rerun()

    # ---------- BLOQUEIOS ----------
    with t2:
        with st.form("f_b"):
            sel_b = st.selectbox("Tema para Bloquear", options=db['lista_temas'])
            if st.form_submit_button("🚫 Bloquear"):
                acao_planilha("bloqueios", "add", [sel_b.split(" - ")[0], date.today().isoformat()],
                              msg="Tema bloqueado"); st.rerun()

        st.divider()
        bloqueios = db.get('bloqueios', [])
        st.caption(f"{len(bloqueios)} tema(s) bloqueado(s)")
        for i, b in enumerate(bloqueios):
            num = str(b.get('tema'))
            c_t, c_b = st.columns([6, 1])
            c_t.markdown(f'<div class="linha-item">🚫 <b>{html.escape(num)}</b> · '
                         f'{html.escape(str(db["mapa_temas"].get(num, "???")))} '
                         f'<span style="color:#6B7383">({formatar_data_br(b.get("data"))})</span></div>',
                         unsafe_allow_html=True)
            with c_b.popover("🗑️", help="Remover bloqueio"):
                st.write(f"Desbloquear tema **{num}**?")
                if st.button("Sim, remover", key=f"crb{i}", type="primary"):
                    acao_planilha("bloqueios", "del", linha=i + 2, msg="Bloqueio removido"); st.rerun()

    # ---------- HISTÓRICO ----------
    with t3:
        st.subheader("Registrar Realização")
        sel_h = st.selectbox("Selecione o Tema", options=[""] + db['lista_temas'])
        if sel_h:
            num_tema = sel_h.split(" - ")[0]
            if any(str(bl.get('tema')) == str(num_tema) for bl in db['bloqueios']):
                st.error("⚠️ TEMA BLOQUEADO!")
            registros = [datetime.strptime(str(list(h.values())[0]).split('T')[0], "%Y-%m-%d").date()
                         for h in db['historico'] if str(list(h.values())[1]) == str(num_tema)]
            if registros:
                u = max(registros)
                st.warning(f"ℹ️ Já apresentado em {formatar_data_br(u)} "
                           f"(há {(date.today() - u).days} dias) · {len(registros)}x no total.")
            else:
                st.success("✅ Nenhum registro anterior para este tema.")

        with st.form("f_h_real"):
            dt = st.date_input("Data da Reunião", value=date.today(), format="DD/MM/YYYY")
            if st.form_submit_button("✅ Confirmar Realização"):
                if sel_h:
                    acao_planilha("historico", "add", [dt.isoformat(), sel_h.split(" - ")[0]],
                                  msg="Realização registrada"); st.rerun()
                else:
                    st.warning("Selecione um tema antes de confirmar.")

        st.divider()
        historico = db.get('historico', [])
        st.caption(f"{len(historico)} registro(s) — do mais recente para o mais antigo")
        todos = st.checkbox("Mostrar todo o histórico", value=False)
        lista = list(reversed(historico))
        if not todos: lista = lista[:25]

        for i, h in enumerate(lista):
            idx = len(historico) - i + 1
            val = list(h.values())
            c_t, c_b = st.columns([6, 1])
            c_t.markdown(f'<div class="linha-item">📅 {formatar_data_br(val[0])} — '
                         f'<b>{html.escape(str(val[1]))}</b> · '
                         f'{html.escape(str(db["mapa_temas"].get(str(val[1]), "???")))}</div>',
                         unsafe_allow_html=True)
            with c_b.popover("🗑️", help="Excluir registro"):
                st.write("Excluir este registro?")
                if st.button("Sim, excluir", key=f"crh{i}", type="primary"):
                    acao_planilha("historico", "del", linha=idx, msg="Registro excluído"); st.rerun()

        if not todos and len(historico) > 25:
            st.caption(f"Mostrando 25 de {len(historico)}. Marque a caixa acima para ver tudo.")

# --- LOGIN ---
if 'logado' not in st.session_state: st.session_state['logado'] = False
if st.session_state['logado']:
    area_admin()
else:
    mural()
    st.divider()
    with st.form("login"):
        senha = st.text_input("Senha Admin:", type="password")
        if st.form_submit_button("Entrar"):
            if senha == SENHA_ADMIN:
                st.session_state['logado'] = True; st.rerun()
            else:
                st.error("Incorreta")
