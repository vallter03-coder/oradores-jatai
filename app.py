import html
import json
import streamlit as st
import streamlit.components.v1 as components
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from datetime import datetime, date, timedelta

# ==========================================
# 1. CONFIGURAÇÕES E CONEXÃO
# ==========================================
LINK_PLANILHA = "https://docs.google.com/spreadsheets/d/1_xQuUAsP5klPeats3lqiSnZx54vzAZHYsoVBg4cnMpQ/edit?usp=sharing"
ENDERECO_SALAO = "Rua João Vieira Nunes, 284, Parque Jataí, Votorantim/SP - CEP 18117-220"
HORARIO_PADRAO = "Sábado às 18:30"  # usado só se a aba "config" da planilha não existir
LINK_MAPS = "https://maps.app.goo.gl/36kLuQvSyK1norNm6"
DIAS_SEMANA = ["Domingo", "Segunda-feira", "Terça-feira", "Quarta-feira",
               "Quinta-feira", "Sexta-feira", "Sábado"]

# Senha pode ficar no secrets.toml (senha_admin = "..."). Sem isso, continua "1234".
SENHA_ADMIN = str(st.secrets.get("senha_admin", "1234"))

st.set_page_config(page_title="Oradores Parque Jataí", page_icon="🏛️",
                   layout="wide", initial_sidebar_state="collapsed")

def formatar_data_br(data_iso):
    try:
        return datetime.strptime(str(data_iso).split('T')[0], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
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

def recarregar():
    st.cache_data.clear()
    st.session_state['db'] = carregar_dados()

def acao_planilha(aba, tipo, dados=None, linha=None, msg=None):
    try:
        with st.spinner("Salvando..."):
            ws = get_gc_client().open_by_url(LINK_PLANILHA).worksheet(aba)
            if tipo == "add": ws.append_row(dados)
            elif tipo == "del": ws.delete_rows(linha)
            elif tipo == "upd": ws.update(range_name=f"A{linha}:C{linha}", values=[dados])
            recarregar()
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
            recarregar()
        st.toast("Dia e horário atualizados!", icon="✅")
        return True
    except Exception as e:
        st.error(f"Erro: {e}")
        return False

def temas_do_orador(orador):
    """Devolve [(numero, titulo), ...] em ordem numérica."""
    ids_raw = str(orador.get('temas_ids', '')).replace('.', ',').split(',')
    ids = sorted({t.strip() for t in ids_raw if t.strip().isdigit()}, key=int)
    return [(i, db['mapa_temas'].get(i, '???')) for i in ids]

def horario_atual():
    return db.get('horario', HORARIO_PADRAO)

def ultima_reuniao():
    """Data da reunião mais recente (hoje, se hoje for o dia da reunião)."""
    dia = horario_atual().partition(" às ")[0]
    hoje = date.today()
    if dia not in DIAS_SEMANA:
        return hoje
    alvo = (DIAS_SEMANA.index(dia) - 1) % 7  # Python: segunda=0 ... domingo=6
    return hoje - timedelta(days=(hoje.weekday() - alvo) % 7)

def registros_do_tema(num):
    out = []
    for h in db.get('historico', []):
        v = list(h.values())
        if len(v) >= 2 and str(v[1]) == str(num):
            try:
                out.append(datetime.strptime(str(v[0]).split('T')[0], "%Y-%m-%d").date())
            except ValueError:
                pass
    return out

def tema_bloqueado(num):
    return any(str(b.get('tema')) == str(num) for b in db.get('bloqueios', []))

# ==========================================
# 2. ESTILO
# ==========================================
st.markdown("""
<style>
    :root{
        --bg:#0E1117; --surf:#1C1E26; --bd:#2E3340;
        --txt:#E9ECF1; --mut:#9AA3B2; --acc:#5D9CEC;
        --azul:#2563EB; --verde:#16A34A; --vermelho:#DC2626;
    }
    .stApp { background-color: var(--bg); color: var(--txt); }
    .block-container { padding-top: 2rem; max-width: 1000px; }

    /* Botões normais */
    .stButton button, .stFormSubmitButton button {
        border-radius: 10px !important; font-weight: 600 !important;
        min-height: 42px; transition: filter .15s, border-color .15s;
    }
    .stButton button[kind="secondary"] {
        background:#262A36 !important; border:1px solid var(--bd) !important; color:var(--txt) !important;
    }
    .stButton button[kind="secondary"]:hover { border-color: var(--acc) !important; }
    /* Botões principais (salvar / confirmar) em azul */
    .stButton button[kind="primary"], .stFormSubmitButton button[kind="primaryFormSubmit"],
    .stFormSubmitButton button[kind="secondaryFormSubmit"] {
        background: var(--azul) !important; border: none !important; color:#fff !important;
    }
    .stButton button[kind="primary"]:hover, .stFormSubmitButton button:hover { filter: brightness(1.12); }
    /* Botões de confirmar exclusão em vermelho */
    [class*="st-key-del_"] button { background: var(--vermelho) !important; border:none !important; color:#fff !important; }

    /* Cartão do salão */
    .hero-title { font-size: 1.15rem; font-weight: 700; margin-bottom: 6px; }
    .hero-linha { color: var(--mut); font-size: .92rem; margin-bottom: 4px; }
    .hero-hora {
        display:inline-block; margin: 6px 0 4px; padding: 5px 12px; border-radius: 999px;
        background: rgba(37,99,235,.15); border:1px solid rgba(93,156,236,.45);
        color:#BFD7FF; font-weight:700; font-size:.95rem;
    }
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 14px !important; border-color: var(--bd) !important;
    }

    /* Cartão do orador */
    .item-box {
        border: 1px solid var(--bd); border-left: 3px solid var(--acc); border-radius: 12px;
        margin-bottom: 10px; background: linear-gradient(180deg,#1F222C,#191C24); overflow: hidden;
    }
    .item-header {
        display:flex; align-items:center; justify-content:space-between; gap:10px;
        padding: 10px 14px; font-weight: 700; font-size:.95rem; color: var(--acc);
    }
    .cargo-tag {
        font-size:.68rem; font-weight:600; color: var(--mut); background:#2B3040;
        border:1px solid var(--bd); padding:2px 9px; border-radius:999px; white-space:nowrap;
    }
    .item-body { padding: 0 14px 12px; display:flex; flex-wrap:wrap; gap:6px; }
    .tema-chip {
        font-size:.78rem; color:#C9D2E0; background:#262A36;
        border:1px solid var(--bd); border-radius:8px; padding:4px 9px; line-height:1.35;
    }
    .tema-chip b { color: var(--acc); }
    .sem-tema { font-size:.78rem; color:#6B7383; font-style:italic; padding:0 14px 12px; }

    /* Admin */
    .linha-item { padding:8px 0; font-size:.93rem; color:#D5DBE5; }
    .ajuda { color: var(--mut); font-size:.88rem; margin: -4px 0 12px; }
    .resumo {
        background: var(--surf); border:1px solid var(--bd); border-radius:12px;
        padding: 12px 14px; text-align:center;
    }
    .resumo .n { font-size:1.35rem; font-weight:800; color:#fff; }
    .resumo .l { font-size:.78rem; color: var(--mut); }
    .stTabs [data-baseweb="tab-list"] { gap: 6px; flex-wrap: wrap; }
    .stTabs [data-baseweb="tab"] {
        background:#1C1E26; border:1px solid var(--bd); border-radius: 10px; padding: 8px 14px;
    }
    .stTabs [aria-selected="true"] { background: rgba(37,99,235,.18); border-color: var(--azul); }
    .stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display:none; }
</style>
""", unsafe_allow_html=True)

def botoes_endereco(texto, link):
    """Botões 'Maps' e 'Copiar' com visual próprio (azul e verde)."""
    components.html(f"""
<style>
  body {{ margin:0; font-family:"Source Sans Pro","Source Sans 3",system-ui,sans-serif; }}
  .row {{ display:flex; gap:10px; }}
  .b {{ flex:1; display:flex; align-items:center; justify-content:center; gap:8px;
        height:44px; border-radius:10px; font-weight:700; font-size:15px; color:#fff;
        text-decoration:none; cursor:pointer; border:none; font-family:inherit;
        transition: filter .15s, transform .1s; }}
  .b:hover {{ filter:brightness(1.12); }}
  .b:active {{ transform:scale(.98); }}
  .maps {{ background:#2563EB; }}
  .copy {{ background:#16A34A; }}
</style>
<div class="row">
  <a class="b maps" href="{html.escape(link)}" target="_blank" rel="noopener">📍 Abrir no Maps</a>
  <button class="b copy" id="c">📋 Copiar endereço</button>
</div>
<script>
  const txt = {json.dumps(texto)};
  const btn = document.getElementById('c');
  const rotulo = btn.textContent;
  function ok() {{ btn.textContent = '✅ Copiado!'; setTimeout(() => btn.textContent = rotulo, 2000); }}
  function alternativo() {{
    const a = document.createElement('textarea'); a.value = txt; document.body.appendChild(a); a.select();
    try {{ document.execCommand('copy'); ok(); }} catch (e) {{ btn.textContent = 'Não foi possível copiar'; }}
    a.remove();
  }}
  btn.onclick = () => {{
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(txt).then(ok, alternativo);
    else alternativo();
  }};
</script>
""", height=48)

# ==========================================
# 3. PÁGINA PÚBLICA
# ==========================================
def mural():
    horario = horario_atual()
    with st.container(border=True):
        st.markdown(
            f'<div class="hero-title">🏛️ Salão do Reino — Parque Jataí</div>'
            f'<div class="hero-linha">📍 {html.escape(ENDERECO_SALAO)}</div>'
            f'<div class="hero-hora">🕒 Reunião: {html.escape(horario)}</div>',
            unsafe_allow_html=True)
        texto_copia = f"🏛️ *Salão Jataí*\n📍 {ENDERECO_SALAO}\n🕒 {horario}\n🗺️ {LINK_MAPS}"
        botoes_endereco(texto_copia, LINK_MAPS)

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

# ==========================================
# 4. ÁREA DO ADMINISTRADOR
# ==========================================
def ajuda(texto):
    st.markdown(f'<div class="ajuda">{texto}</div>', unsafe_allow_html=True)

def aba_registrar():
    ajuda("Depois da reunião, escolha o tema que foi apresentado e confirme. "
          "O app avisa se o tema está bloqueado ou foi feito recentemente.")
    sel_h = st.selectbox("1️⃣ Qual tema foi apresentado?", options=db['lista_temas'], index=None,
                         placeholder="Digite o número ou parte do título...")
    if sel_h:
        num_tema = sel_h.split(" - ")[0]
        if tema_bloqueado(num_tema):
            st.error("⚠️ Este tema está BLOQUEADO.")
        registros = registros_do_tema(num_tema)
        if registros:
            u = max(registros)
            st.warning(f"ℹ️ Já apresentado em {formatar_data_br(u)} "
                       f"(há {(date.today() - u).days} dias) · {len(registros)}x no total.")
        else:
            st.success("✅ Nenhum registro anterior para este tema.")

    dt = st.date_input("2️⃣ Data da reunião", value=ultima_reuniao(), format="DD/MM/YYYY")
    if st.button("✅ Confirmar registro", type="primary", use_container_width=True, disabled=not sel_h):
        num_tema = sel_h.split(" - ")[0]
        if dt in registros_do_tema(num_tema):
            st.warning("Este tema já está registrado nessa data.")
        elif acao_planilha("historico", "add", [dt.isoformat(), num_tema], msg="Registro salvo!"):
            st.rerun()

    st.divider()
    historico = db.get('historico', [])
    st.markdown("**📜 Últimos registros**")
    todos = st.toggle("Mostrar todo o histórico", value=False)
    lista = list(reversed(historico))
    if not todos: lista = lista[:15]
    if not lista:
        st.caption("Nenhum registro ainda.")
    for i, h in enumerate(lista):
        idx = len(historico) - i + 1
        val = list(h.values())
        if len(val) < 2: continue
        c_t, c_b = st.columns([7, 1])
        c_t.markdown(f'<div class="linha-item">📅 {formatar_data_br(val[0])} — '
                     f'<b>{html.escape(str(val[1]))}</b> · '
                     f'{html.escape(str(db["mapa_temas"].get(str(val[1]), "???")))}</div>',
                     unsafe_allow_html=True)
        with c_b.popover("🗑️", help="Excluir registro", use_container_width=True):
            st.write("Excluir este registro?")
            if st.button("Sim, excluir", key=f"del_h{i}", use_container_width=True):
                if acao_planilha("historico", "del", linha=idx, msg="Registro excluído"): st.rerun()
    if not todos and len(historico) > 15:
        st.caption(f"Mostrando 15 de {len(historico)}.")

def aba_oradores():
    ajuda("Cadastre novos oradores ou toque em ✏️ para editar nome, cargo e temas.")
    if 'edit_idx' not in st.session_state: st.session_state['edit_idx'] = None
    ex = st.session_state['edit_idx']
    if ex is not None and ex >= len(db['oradores']):
        ex = st.session_state['edit_idx'] = None

    titulo = f"✏️ Editando: {db['oradores'][ex].get('nome')}" if ex is not None else "➕ Adicionar novo orador"
    with st.expander(titulo, expanded=ex is not None):
        with st.form("f_or", clear_on_submit=ex is None):
            n = st.text_input("Nome", value=str(db['oradores'][ex]['nome']) if ex is not None else "",
                              key=f"n_{ex}")
            cargos = ["Ancião", "Servo Ministerial"]
            atual = str(db['oradores'][ex].get('cargo', '')) if ex is not None else ""
            c = st.radio("Cargo", cargos, horizontal=True,
                         index=cargos.index(atual) if atual in cargos else 0, key=f"c_{ex}")
            def_t = [f"{num} - {tit}" for num, tit in temas_do_orador(db['oradores'][ex])
                     if num in db['mapa_temas']] if ex is not None else []
            sel_t = st.multiselect("Temas", options=db['lista_temas'], default=def_t, key=f"t_{ex}",
                                   placeholder="Escolha um ou mais temas")
            salvar = st.form_submit_button("💾 Salvar", use_container_width=True)
        if ex is not None and st.button("✖️ Cancelar edição", use_container_width=True):
            st.session_state['edit_idx'] = None; st.rerun()
        if salvar:
            ids_finais = ", ".join([x.split(" - ")[0] for x in sel_t])
            if not n.strip():
                st.warning("Informe o nome do orador.")
            elif acao_planilha("oradores", "add" if ex is None else "upd",
                               [n.strip(), c, ids_finais], linha=None if ex is None else ex + 2,
                               msg="Orador salvo!"):
                st.session_state['edit_idx'] = None; st.rerun()

    filtro = st.text_input("filtro_or", placeholder="🔎 Procurar orador...",
                           label_visibility="collapsed").strip().lower()
    for i, o in enumerate(db.get('oradores', [])):
        nome = str(o.get('nome', ''))
        if filtro and filtro not in nome.lower(): continue
        col_t, col_e, col_d = st.columns([6, 1, 1])
        col_t.markdown(f'<div class="linha-item">👤 {html.escape(nome)} '
                       f'<span style="color:#6B7383">· {len(temas_do_orador(o))} tema(s)</span></div>',
                       unsafe_allow_html=True)
        if col_e.button("✏️", key=f"e{i}", help="Editar", use_container_width=True):
            st.session_state['edit_idx'] = i; st.rerun()
        with col_d.popover("🗑️", help="Excluir", use_container_width=True):
            st.write(f"Excluir **{nome}**?")
            if st.button("Sim, excluir", key=f"del_o{i}", use_container_width=True):
                if acao_planilha("oradores", "del", linha=i + 2, msg="Orador excluído"):
                    st.session_state['edit_idx'] = None; st.rerun()

def aba_bloqueios():
    ajuda("Temas bloqueados aparecem com aviso na hora de registrar. "
          "Use para temas que não devem ser apresentados por enquanto.")
    with st.form("f_b", clear_on_submit=True):
        sel_b = st.selectbox("Tema para bloquear", options=db['lista_temas'], index=None,
                             placeholder="Digite o número ou parte do título...")
        if st.form_submit_button("🚫 Bloquear tema", use_container_width=True):
            if not sel_b:
                st.warning("Escolha um tema.")
            elif tema_bloqueado(sel_b.split(" - ")[0]):
                st.info("Esse tema já está bloqueado.")
            elif acao_planilha("bloqueios", "add", [sel_b.split(" - ")[0], date.today().isoformat()],
                               msg="Tema bloqueado"):
                st.rerun()

    bloqueios = db.get('bloqueios', [])
    st.markdown(f"**{len(bloqueios)} tema(s) bloqueado(s)**")
    for i, b in enumerate(bloqueios):
        num = str(b.get('tema'))
        c_t, c_b = st.columns([7, 1])
        c_t.markdown(f'<div class="linha-item">🚫 <b>{html.escape(num)}</b> · '
                     f'{html.escape(str(db["mapa_temas"].get(num, "???")))} '
                     f'<span style="color:#6B7383">(desde {formatar_data_br(b.get("data"))})</span></div>',
                     unsafe_allow_html=True)
        with c_b.popover("🔓", help="Desbloquear", use_container_width=True):
            st.write(f"Desbloquear tema **{num}**?")
            if st.button("Sim, desbloquear", key=f"del_b{i}", use_container_width=True):
                if acao_planilha("bloqueios", "del", linha=i + 2, msg="Tema desbloqueado"): st.rerun()

def aba_reuniao():
    ajuda("Altere o dia e o horário que aparecem na página inicial e no texto do botão “Copiar endereço”.")
    atual = horario_atual()
    dia_atual, _, hora_atual = atual.partition(" às ")
    try:
        hora_padrao = datetime.strptime(hora_atual.strip(), "%H:%M").time()
    except ValueError:
        hora_padrao = datetime.strptime("18:30", "%H:%M").time()

    with st.form("f_horario"):
        c1, c2 = st.columns(2)
        dia = c1.selectbox("Dia da semana", DIAS_SEMANA,
                           index=DIAS_SEMANA.index(dia_atual) if dia_atual in DIAS_SEMANA else 6)
        hora = c2.time_input("Horário", value=hora_padrao, step=300)
        if st.form_submit_button("💾 Salvar dia e horário", use_container_width=True):
            novo = f"{dia} às {hora.strftime('%H:%M')}"
            if novo == atual:
                st.info("Nada mudou.")
            elif salvar_horario(novo):
                st.rerun()
    st.caption(f"Hoje aparece assim na página: 🕒 Reunião: **{atual}**")

def area_admin():
    c_tit, c_at, c_sair = st.columns([4, 1.2, 1])
    c_tit.markdown("## 🔒 Painel do Administrador")
    if c_at.button("🔄 Atualizar", use_container_width=True, help="Buscar dados novos da planilha"):
        recarregar(); st.toast("Dados atualizados", icon="🔄"); st.rerun()
    if c_sair.button("🚪 Sair", use_container_width=True):
        st.session_state['logado'] = False; st.rerun()

    r1, r2, r3 = st.columns(3)
    for col, n, l in [(r1, len(db.get('oradores', [])), "Oradores"),
                      (r2, len(db.get('bloqueios', [])), "Temas bloqueados"),
                      (r3, html.escape(horario_atual()), "Reunião")]:
        col.markdown(f'<div class="resumo"><div class="n">{n}</div><div class="l">{l}</div></div>',
                     unsafe_allow_html=True)
    st.write("")

    t1, t2, t3, t4 = st.tabs(["📅 Registrar discurso", "👥 Oradores", "🚫 Bloqueios", "🕒 Dia e horário"])
    with t1: aba_registrar()
    with t2: aba_oradores()
    with t3: aba_bloqueios()
    with t4: aba_reuniao()

# ==========================================
# 5. LOGIN
# ==========================================
if 'logado' not in st.session_state: st.session_state['logado'] = False
if st.session_state['logado']:
    area_admin()
else:
    mural()
    st.write("")
    with st.expander("🔒 Acesso do administrador"):
        with st.form("login"):
            senha = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar", use_container_width=True):
                if senha == SENHA_ADMIN:
                    st.session_state['logado'] = True; st.rerun()
                else:
                    st.error("Senha incorreta")
