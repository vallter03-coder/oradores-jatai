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

def ler_data(valor):
    """Aceita '2026-12-06' ou '06/12/2026' e devolve date (ou None)."""
    txt = str(valor).split('T')[0].strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            pass
    return None

def formatar_data_br(valor):
    d = ler_data(valor)
    return d.strftime("%d/%m/%Y") if d else str(valor)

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

def orador_oculto(orador):
    return str(orador.get('oculto', '')).strip().lower() in ("sim", "s", "x", "1", "true")

def definir_oculto(i, ocultar):
    """Marca/desmarca a coluna 'oculto' (D) do orador na linha i+2. Cria o cabeçalho se faltar."""
    try:
        with st.spinner("Salvando..."):
            ws = get_gc_client().open_by_url(LINK_PLANILHA).worksheet("oradores")
            if str(ws.acell("D1").value or "").strip().lower() != "oculto":
                ws.update_acell("D1", "oculto")
            ws.update_acell(f"D{i + 2}", "sim" if ocultar else "")
            recarregar()
        st.toast("Orador ocultado da lista" if ocultar else "Orador visível de novo",
                 icon=":material/visibility_off:" if ocultar else ":material/visibility:")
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
        d = ler_data(h.get('data', ''))
        if d and str(h.get('tema_numero', '')).strip() == str(num):
            out.append(d)
    return out

def tema_bloqueado(num):
    return any(str(b.get('tema')) == str(num) for b in db.get('bloqueios', []))

# ==========================================
# 2. ESTILO
# ==========================================
def icone(nome, cls=""):
    return f'<span class="ms {cls}">{nome}</span>'

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,300..600,0..1,0&display=block');
    :root{
        --bg:#0B0F17; --surf:#121925; --surf2:#172031; --bd:#222C3C; --bd2:#2C3850;
        --txt:#E6EAF2; --mut:#8B95A7; --acc:#4F8CFF; --acc2:#7AA8FF;
        --verde:#10B981; --vermelho:#EF4444; --ambar:#F59E0B;
    }
    .block-container { padding-top: 1.6rem; padding-bottom: 3rem; max-width: 960px; }
    header[data-testid="stHeader"], [data-testid="stToolbar"] { display: none !important; }
    .ms {
        font-family: 'Material Symbols Rounded'; font-weight: 400; font-style: normal;
        font-size: 1.15em; line-height: 1; vertical-align: -0.2em; letter-spacing: normal;
        font-variation-settings: 'FILL' 0, 'wght' 400, 'opsz' 24; user-select: none;
    }

    /* Rótulos dos campos mais legíveis */
    [data-testid="stWidgetLabel"] p { color: #A9B3C2 !important; font-weight: 500 !important; font-size: .88rem !important; }
    input, textarea, [data-baseweb="select"] > div { font-size: .95rem !important; }

    /* Botões */
    .stButton button, .stFormSubmitButton button, [data-testid="stPopover"] button {
        border-radius: 10px !important; font-weight: 500 !important; min-height: 42px;
        transition: filter .15s, border-color .15s, background-color .15s;
    }
    .stButton button[kind="primary"]:hover, .stFormSubmitButton button[kind="primaryFormSubmit"]:hover { filter: brightness(1.1); }
    .stButton button[kind="secondary"], [data-testid="stPopover"] button { color: #B8C1CF !important; }
    .stButton button[kind="secondary"] [data-testid="stIconMaterial"],
    [data-testid="stPopover"] button [data-testid="stIconMaterial"] { color: var(--acc2) !important; }
    [class*="st-key-del_"] button { background: var(--vermelho) !important; border-color: var(--vermelho) !important; color:#fff !important; }

    /* Cartão do salão */
    .hero {
        background: linear-gradient(135deg, #142038 0%, #111826 60%);
        border: 1px solid var(--bd2); border-radius: 16px; padding: 20px 22px 16px; margin-bottom: 12px;
    }
    .hero-kicker { color: var(--acc2); font-size: .72rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
    .hero-title { font-size: 1.4rem; font-weight: 700; color: #EEF1F6; margin: 2px 0 14px; letter-spacing: -.01em; }
    .hero-info { display:flex; flex-wrap:wrap; gap: 10px 22px; }
    .hero-item { display:flex; align-items:flex-start; gap:10px; color:#C9D1DE; font-size:.92rem; line-height:1.35; }
    .hero-item .ms { color: var(--acc2); font-size: 1.3em; }
    .hero-item b { color:#fff; font-weight:700; }

    /* Título de seção */
    .secao { display:flex; align-items:center; gap:10px; margin: 26px 0 10px; }
    .secao h3 { margin:0 !important; padding:0 !important; font-size:1.05rem !important; font-weight:700 !important; color:#DDE3EC !important; }
    .secao .ms { color: var(--acc2); font-size: 1.3rem; }
    .contador { margin-left:auto; color: var(--mut); font-size:.82rem; }

    /* Cartão do orador */
    .item-box {
        border: 1px solid var(--bd); border-radius: 14px; margin-bottom: 10px;
        background: var(--surf); overflow: hidden; transition: border-color .15s;
    }
    .item-box:hover { border-color: var(--bd2); }
    .item-header { display:flex; align-items:center; gap:12px; padding: 12px 14px 10px; }
    .avatar {
        width:36px; height:36px; border-radius:50%; flex: 0 0 36px;
        display:flex; align-items:center; justify-content:center;
        background: rgba(79,140,255,.14); color: var(--acc2); font-weight:800; font-size:.85rem;
    }
    .nome { color:#E2E7EF; font-weight:600; font-size:.97rem; }
    .cargo-tag {
        margin-left:auto; font-size:.7rem; font-weight:600; color: var(--mut);
        border:1px solid var(--bd2); padding:3px 10px; border-radius:999px; white-space:nowrap;
    }
    .item-body { padding: 0 14px 14px 62px; display:flex; flex-wrap:wrap; gap:6px; }
    .tema-chip {
        font-size:.8rem; color:#C9D1DE; background: var(--surf2);
        border-radius:8px; padding:4px 10px; line-height:1.4;
    }
    .tema-chip b { color: var(--acc2); font-weight:700; margin-right:2px; }
    .sem-tema { font-size:.8rem; color:#6B7383; font-style:italic; padding:0 14px 14px 62px; }
    @media (max-width: 640px) {
        .item-body, .sem-tema { padding-left: 14px; }
        .hero-title { font-size: 1.25rem; }
    }

    /* Admin */
    .linha-item { padding:9px 0; font-size:.93rem; color:#D5DBE5; display:flex; align-items:center; gap:8px; }
    .linha-item .ms { color: var(--mut); }
    .linha-item .sub { color:#6B7383; }
    .li-txt { display:flex; flex-direction:column; min-width:0; line-height:1.3; }
    .li-nome { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .li-txt .sub { font-size:.8rem; }
    .linha-item.oculto .li-nome, .linha-item.oculto .avatar { opacity: .45; }
    .tag-oculto {
        font-size:.68rem; font-weight:600; color:#FCD34D; background: rgba(245,158,11,.14);
        border:1px solid rgba(245,158,11,.4); padding:2px 8px; border-radius:999px; white-space:nowrap;
    }
    .ajuda {
        display:flex; gap:10px; align-items:flex-start; color: var(--mut); font-size:.88rem;
        background: rgba(79,140,255,.06); border:1px solid rgba(79,140,255,.18);
        border-radius:10px; padding:10px 12px; margin: 4px 0 16px;
    }
    .ajuda .ms { color: var(--acc2); }
    .resumo-grid { display:grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 14px 0 18px; }
    .resumo {
        background: var(--surf); border:1px solid var(--bd); border-radius:14px;
        padding: 12px 14px; display:flex; align-items:center; gap:12px; min-width:0;
    }
    .resumo .ico {
        width:38px; height:38px; border-radius:10px; flex:0 0 38px;
        display:flex; align-items:center; justify-content:center; font-size:1.3rem;
    }
    .resumo .n { font-size:1.05rem; font-weight:700; line-height:1.2; }
    .resumo .l { font-size:.75rem; color: var(--mut); }
    .admin-titulo { display:flex; align-items:center; gap:10px; font-size:1.3rem; font-weight:700; color:#E2E7EF; }
    .admin-titulo .ms { color: var(--acc2); font-size:1.45rem; }

    /* No celular: linhas com botões continuam em uma linha só */
    @media (max-width: 640px) {
        [class*="st-key-row_"] [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 8px !important; }
        [class*="st-key-row_"] [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; flex: 0 0 44px !important; }
        [class*="st-key-row_"] [data-testid="stHorizontalBlock"] { gap: 6px !important; }
        [class*="st-key-row_"] [data-testid="stColumn"]:first-child { flex: 1 1 auto !important; }
        .st-key-row_top [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; }
        .st-key-row_top [data-testid="stColumn"] { flex: 1 1 0 !important; }
        .st-key-row_top [data-testid="stColumn"]:first-child { flex: 1 1 100% !important; }
        .resumo-grid { gap: 8px; }
        .resumo { padding: 10px; flex-direction: column; align-items: flex-start; gap: 4px; }
        .resumo .ico { display: none; }
        .resumo .n { font-size: .9rem; }
        .admin-titulo { font-size: 1.15rem; margin-bottom: 8px; }
    }

    /* Menu do painel: 4 botões com contorno, aba ativa em azul com brilho */
    .stTabs [data-baseweb="tab-list"] {
        display: grid !important; grid-template-columns: repeat(4, 1fr); gap: 8px;
        background: var(--surf); border: 1px solid var(--bd); border-radius: 16px; padding: 8px;
        box-sizing: border-box; width: 100% !important; overflow: visible !important;
    }
    .stTabs [data-baseweb="tab"] {
        justify-content: center; height: auto; margin: 0; padding: 11px 8px; cursor: pointer;
        background: linear-gradient(180deg, #1B2436, #151C2A);
        border: 1px solid var(--bd2) !important; border-radius: 11px;
        box-shadow: inset 0 1px 0 rgba(255,255,255,.05), 0 1px 2px rgba(0,0,0,.35);
        color: #AEB8C8; font-weight: 500;
        transition: border-color .15s, box-shadow .15s, color .15s, transform .1s;
    }
    .stTabs [data-baseweb="tab"] p { color: inherit !important; font-weight: inherit !important; font-size: .9rem; }
    .stTabs [data-baseweb="tab"] span[role="img"] { color: var(--acc2); margin-right: 2px; }
    .stTabs [data-baseweb="tab"]:hover {
        color: #fff; border-color: rgba(79,140,255,.65) !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,.06), 0 0 0 3px rgba(79,140,255,.12), 0 0 16px rgba(79,140,255,.18);
    }
    .stTabs [data-baseweb="tab"]:active { transform: scale(.98); }
    .stTabs [aria-selected="true"], .stTabs [aria-selected="true"]:hover {
        background: linear-gradient(135deg, #5B97FF, #3A6FE3); color: #fff !important; font-weight: 600;
        border-color: #7AA8FF !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,.25), 0 0 0 3px rgba(79,140,255,.18), 0 6px 18px rgba(79,140,255,.35);
    }
    .stTabs [aria-selected="true"] span[role="img"] { color: #fff; }
    .stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display:none; }
    [data-testid="stTabs"]::after { display: none !important; }
    .stTabs [data-baseweb="tab-panel"] { padding-top: 16px; }
    @media (max-width: 640px) {
        .stTabs [data-baseweb="tab-list"] { grid-template-columns: repeat(2, 1fr); }
    }
</style>
""", unsafe_allow_html=True)

def botoes_endereco(texto, link):
    """Botões 'Maps' e 'Copiar' com visual próprio."""
    components.html(f"""
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@600;700&display=swap" rel="stylesheet">
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,400,0..1,0&display=block" rel="stylesheet">
<style>
  body {{ margin:0; font-family:Inter,system-ui,sans-serif; }}
  .row {{ display:flex; gap:10px; }}
  .b {{ flex:1; display:flex; align-items:center; justify-content:center; gap:8px;
        height:44px; border-radius:10px; font-weight:600; font-size:14.5px; color:#fff;
        text-decoration:none; cursor:pointer; border:1px solid transparent; font-family:inherit;
        transition: filter .15s, transform .1s, background-color .15s; }}
  .b:hover {{ filter:brightness(1.12); }}
  .b:active {{ transform:scale(.98); }}
  .maps {{ background:#4F8CFF; }}
  .copy {{ background:rgba(16,185,129,.14); color:#6EE7B7; border-color:rgba(16,185,129,.45); }}
  .copy.ok {{ background:#10B981; color:#fff; }}
  .ms {{ font-family:'Material Symbols Rounded'; font-size:20px; line-height:1; }}
</style>
<div class="row">
  <a class="b maps" href="{html.escape(link)}" target="_blank" rel="noopener"><span class="ms">near_me</span>Abrir no Maps</a>
  <button class="b copy" id="c"><span class="ms" id="ci">content_copy</span><span id="ct">Copiar endereço</span></button>
</div>
<script>
  const txt = {json.dumps(texto)};
  const btn = document.getElementById('c'), ci = document.getElementById('ci'), ct = document.getElementById('ct');
  function ok() {{
    btn.classList.add('ok'); ci.textContent = 'check'; ct.textContent = 'Copiado!';
    setTimeout(() => {{ btn.classList.remove('ok'); ci.textContent = 'content_copy'; ct.textContent = 'Copiar endereço'; }}, 2000);
  }}
  function alternativo() {{
    const a = document.createElement('textarea'); a.value = txt; document.body.appendChild(a); a.select();
    try {{ document.execCommand('copy'); ok(); }} catch (e) {{ ct.textContent = 'Não foi possível copiar'; }}
    a.remove();
  }}
  btn.onclick = () => {{
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(txt).then(ok, alternativo);
    else alternativo();
  }};
</script>
""", height=48)

def titulo_secao(icon, texto, contador=""):
    extra = f'<span class="contador">{contador}</span>' if contador else ""
    st.markdown(f'<div class="secao">{icone(icon)}<h3>{texto}</h3>{extra}</div>', unsafe_allow_html=True)

def iniciais(nome):
    partes = [p for p in str(nome).split() if p]
    if not partes: return "?"
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()

# ==========================================
# 3. PÁGINA PÚBLICA
# ==========================================
def mural():
    horario = horario_atual()
    st.markdown(
        f'<div class="hero">'
        f'<div class="hero-kicker">Salão do Reino</div>'
        f'<div class="hero-title">Parque Jataí</div>'
        f'<div class="hero-info">'
        f'<div class="hero-item">{icone("schedule")}<span>Reunião<br><b>{html.escape(horario)}</b></span></div>'
        f'<div class="hero-item">{icone("location_on")}<span>Endereço<br><b>{html.escape(ENDERECO_SALAO)}</b></span></div>'
        f'</div></div>', unsafe_allow_html=True)
    texto_copia = f"🏛️ *Salão Jataí*\n📍 {ENDERECO_SALAO}\n🕒 {horario}\n🗺️ {LINK_MAPS}"
    botoes_endereco(texto_copia, LINK_MAPS)

    oradores = [o for o in db.get('oradores', [])
                if str(o.get('nome', '')).strip() and str(o.get('nome')).upper() != "NONE"
                and not orador_oculto(o)]

    busca_key = "busca"
    busca = str(st.session_state.get(busca_key, "")).strip().lower()
    visiveis = []
    for o in oradores:
        temas = temas_do_orador(o)
        alvo = f"{o.get('nome','')} {' '.join(f'{n} {t}' for n, t in temas)}".lower()
        if not busca or busca in alvo:
            visiveis.append((o, temas))

    titulo_secao("record_voice_over", "Oradores",
                 f"{len(visiveis)} de {len(oradores)}" if busca else f"{len(oradores)} no total")
    st.text_input("Buscar", key=busca_key, placeholder="Buscar por nome, número ou tema…",
                  label_visibility="collapsed", icon=":material/search:")

    if not visiveis:
        st.info("Nenhum orador encontrado para essa busca.", icon=":material/search_off:")

    for o, temas in visiveis:
        nome_txt = str(o.get('nome', '')).strip()
        nome = html.escape(nome_txt.title())
        cargo = html.escape(str(o.get('cargo', '')).strip())
        tag = f'<span class="cargo-tag">{cargo}</span>' if cargo else ''
        if temas:
            chips = "".join(
                f'<span class="tema-chip"><b>{html.escape(n)}</b> {html.escape(str(t))}</span>'
                for n, t in temas)
            corpo = f'<div class="item-body">{chips}</div>'
        else:
            corpo = '<div class="sem-tema">Nenhum tema cadastrado</div>'
        st.markdown(
            f'<div class="item-box"><div class="item-header">'
            f'<div class="avatar">{html.escape(iniciais(nome_txt))}</div>'
            f'<span class="nome">{nome}</span>{tag}</div>{corpo}</div>',
            unsafe_allow_html=True)

# ==========================================
# 4. ÁREA DO ADMINISTRADOR
# ==========================================
def ajuda(texto):
    st.markdown(f'<div class="ajuda">{icone("info")}<span>{texto}</span></div>', unsafe_allow_html=True)

def aba_registrar():
    ajuda("Depois da reunião, escolha o tema que foi apresentado e confirme. "
          "O app avisa se o tema está bloqueado ou foi feito recentemente.")
    sel_h = st.selectbox("Qual tema foi apresentado?", options=db['lista_temas'], index=None,
                         placeholder="Digite o número ou parte do título…")
    if sel_h:
        num_tema = sel_h.split(" - ")[0]
        if tema_bloqueado(num_tema):
            st.error("Este tema está **bloqueado**.", icon=":material/block:")
        registros = registros_do_tema(num_tema)
        if registros:
            u = max(registros)
            st.warning(f"Já apresentado em **{formatar_data_br(u)}** "
                       f"(há {(date.today() - u).days} dias) · {len(registros)}x no total.",
                       icon=":material/history:")
        else:
            st.success("Nenhum registro anterior para este tema.", icon=":material/check_circle:")

    dt = st.date_input("Data da reunião", value=ultima_reuniao(), format="DD/MM/YYYY")
    if st.button("Confirmar registro", type="primary", icon=":material/check:",
                 use_container_width=True, disabled=not sel_h):
        num_tema = sel_h.split(" - ")[0]
        if dt in registros_do_tema(num_tema):
            st.warning("Este tema já está registrado nessa data.")
        elif acao_planilha("historico", "add",  # colunas: tema_numero | tema_titulo | data
                           [num_tema, str(db['mapa_temas'].get(num_tema, '')), dt.isoformat()],
                           msg="Registro salvo!"):
            st.rerun()

    historico = db.get('historico', [])
    titulo_secao("history", "Últimos registros", f"{len(historico)} no total")
    todos = st.toggle("Mostrar todo o histórico", value=False)
    lista = list(reversed(historico))
    if not todos: lista = lista[:15]
    if not lista:
        st.caption("Nenhum registro ainda.")
    for i, h in enumerate(lista):
        idx = len(historico) - i + 1
        num = str(h.get('tema_numero', '')).strip()
        titulo = db["mapa_temas"].get(num) or h.get('tema_titulo') or "???"
        c_t, c_b = st.container(key=f"row_h{i}").columns([7, 1], vertical_alignment="center")
        c_t.markdown(f'<div class="linha-item">{icone("event")}<span>{formatar_data_br(h.get("data", ""))}</span>'
                     f'<span class="sub">·</span><b>{html.escape(num)}</b>'
                     f'<span>{html.escape(str(titulo))}</span></div>',
                     unsafe_allow_html=True)
        with c_b.popover("", icon=":material/delete:", help="Excluir registro", use_container_width=True):
            st.write("Excluir este registro?")
            if st.button("Sim, excluir", key=f"del_h{i}", use_container_width=True):
                if acao_planilha("historico", "del", linha=idx, msg="Registro excluído"): st.rerun()
    if not todos and len(historico) > 15:
        st.caption(f"Mostrando 15 de {len(historico)}.")

def aba_oradores():
    ajuda("Cadastre novos oradores, use o lápis para editar, ou o olho para "
          "<b>ocultar</b> da página quem pediu uma pausa (nada é apagado; toque de novo para mostrar).")
    if 'edit_idx' not in st.session_state: st.session_state['edit_idx'] = None
    ex = st.session_state['edit_idx']
    if ex is not None and ex >= len(db['oradores']):
        ex = st.session_state['edit_idx'] = None

    if ex is not None:
        titulo, icon = f"Editando: {db['oradores'][ex].get('nome')}", ":material/edit:"
    else:
        titulo, icon = "Adicionar novo orador", ":material/person_add:"
    with st.expander(titulo, expanded=ex is not None, icon=icon):
        with st.form("f_or", clear_on_submit=ex is None, border=False):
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
            salvar = st.form_submit_button("Salvar", type="primary", icon=":material/save:",
                                           use_container_width=True)
        if ex is not None and st.button("Cancelar edição", icon=":material/close:", use_container_width=True):
            st.session_state['edit_idx'] = None; st.rerun()
        if salvar:
            ids_finais = ", ".join([x.split(" - ")[0] for x in sel_t])
            if not n.strip():
                st.warning("Informe o nome do orador.")
            elif acao_planilha("oradores", "add" if ex is None else "upd",
                               [n.strip(), c, ids_finais], linha=None if ex is None else ex + 2,
                               msg="Orador salvo!"):
                st.session_state['edit_idx'] = None; st.rerun()

    filtro = st.text_input("Procurar", placeholder="Procurar orador…", label_visibility="collapsed",
                           icon=":material/search:").strip().lower()
    for i, o in enumerate(db.get('oradores', [])):
        nome = str(o.get('nome', ''))
        if filtro and filtro not in nome.lower(): continue
        oculto = orador_oculto(o)
        col_t, col_v, col_e, col_d = st.container(key=f"row_o{i}").columns([6, 1, 1, 1],
                                                                            vertical_alignment="center")
        tag = ' <span class="tag-oculto">Oculto</span>' if oculto else ''
        col_t.markdown(f'<div class="linha-item{" oculto" if oculto else ""}">'
                       f'<div class="avatar">{html.escape(iniciais(nome))}</div>'
                       f'<div class="li-txt"><span class="li-nome">{html.escape(nome.title())}</span>'
                       f'<span class="sub">{len(temas_do_orador(o))} tema(s){tag}</span></div></div>',
                       unsafe_allow_html=True)
        if col_v.button("", icon=":material/visibility_off:" if oculto else ":material/visibility:",
                        key=f"v{i}", use_container_width=True,
                        help="Mostrar de novo na página" if oculto else "Ocultar da página (pausa)"):
            if definir_oculto(i, not oculto): st.rerun()
        if col_e.button("", icon=":material/edit:", key=f"e{i}", help="Editar", use_container_width=True):
            st.session_state['edit_idx'] = i; st.rerun()
        with col_d.popover("", icon=":material/delete:", help="Excluir", use_container_width=True):
            st.write(f"Excluir **{nome}**?")
            if st.button("Sim, excluir", key=f"del_o{i}", use_container_width=True):
                if acao_planilha("oradores", "del", linha=i + 2, msg="Orador excluído"):
                    st.session_state['edit_idx'] = None; st.rerun()

def aba_bloqueios():
    ajuda("Temas bloqueados aparecem com aviso na hora de registrar. "
          "Use para temas que não devem ser apresentados por enquanto.")
    with st.form("f_b", clear_on_submit=True, border=False):
        sel_b = st.selectbox("Tema para bloquear", options=db['lista_temas'], index=None,
                             placeholder="Digite o número ou parte do título…")
        if st.form_submit_button("Bloquear tema", type="primary", icon=":material/block:",
                                 use_container_width=True):
            if not sel_b:
                st.warning("Escolha um tema.")
            elif tema_bloqueado(sel_b.split(" - ")[0]):
                st.info("Esse tema já está bloqueado.")
            elif acao_planilha("bloqueios", "add", [sel_b.split(" - ")[0], date.today().isoformat()],
                               msg="Tema bloqueado"):
                st.rerun()

    bloqueios = db.get('bloqueios', [])
    titulo_secao("block", "Temas bloqueados", f"{len(bloqueios)} no total")
    if not bloqueios:
        st.caption("Nenhum tema bloqueado.")
    for i, b in enumerate(bloqueios):
        num = str(b.get('tema'))
        c_t, c_b = st.container(key=f"row_b{i}").columns([7, 1], vertical_alignment="center")
        c_t.markdown(f'<div class="linha-item">{icone("lock")}<b>{html.escape(num)}</b>'
                     f'<span>{html.escape(str(db["mapa_temas"].get(num, "???")))}</span>'
                     f'<span class="sub">desde {formatar_data_br(b.get("data"))}</span></div>',
                     unsafe_allow_html=True)
        with c_b.popover("", icon=":material/lock_open:", help="Desbloquear", use_container_width=True):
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

    with st.form("f_horario", border=False):
        c1, c2 = st.columns(2)
        dia = c1.selectbox("Dia da semana", DIAS_SEMANA,
                           index=DIAS_SEMANA.index(dia_atual) if dia_atual in DIAS_SEMANA else 6)
        hora = c2.time_input("Horário", value=hora_padrao, step=300)
        if st.form_submit_button("Salvar dia e horário", type="primary", icon=":material/save:",
                                 use_container_width=True):
            novo = f"{dia} às {hora.strftime('%H:%M')}"
            if novo == atual:
                st.info("Nada mudou.")
            elif salvar_horario(novo):
                st.rerun()
    st.caption(f"Hoje aparece assim na página: **{atual}**")

def area_admin():
    c_tit, c_at, c_sair = st.container(key="row_top").columns([4, 1.3, 1], vertical_alignment="center")
    c_tit.markdown(f'<div class="admin-titulo">{icone("admin_panel_settings")}Painel do administrador</div>',
                   unsafe_allow_html=True)
    if c_at.button("Atualizar", icon=":material/refresh:", use_container_width=True,
                   help="Buscar dados novos da planilha"):
        recarregar(); st.toast("Dados atualizados", icon=":material/refresh:"); st.rerun()
    if c_sair.button("Sair", icon=":material/logout:", use_container_width=True):
        st.session_state['logado'] = False; st.rerun()

    n_ocultos = sum(orador_oculto(o) for o in db.get('oradores', []))
    cards = [("groups", "#4F8CFF", "rgba(79,140,255,.14)", len(db.get('oradores', [])) - n_ocultos,
              f"Oradores · {n_ocultos} oculto(s)" if n_ocultos else "Oradores"),
             ("block", "#F59E0B", "rgba(245,158,11,.14)", len(db.get('bloqueios', [])), "Temas bloqueados"),
             ("schedule", "#10B981", "rgba(16,185,129,.14)", html.escape(horario_atual()), "Reunião")]
    st.markdown('<div class="resumo-grid">' + "".join(
        f'<div class="resumo"><div class="ico" style="color:{cor};background:{fundo}">{icone(ic)}</div>'
        f'<div><div class="n" style="color:{cor}">{n}</div><div class="l">{l}</div></div></div>'
        for ic, cor, fundo, n, l in cards) + '</div>', unsafe_allow_html=True)

    t1, t2, t3, t4 = st.tabs([":material/edit_calendar: Registrar discurso", ":material/groups: Oradores",
                              ":material/block: Bloqueios", ":material/schedule: Dia e horário"])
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
    with st.expander("Acesso do administrador", icon=":material/lock:"):
        with st.form("login", border=False):
            senha = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar", type="primary", icon=":material/login:",
                                     use_container_width=True):
                if senha == SENHA_ADMIN:
                    st.session_state['logado'] = True; st.rerun()
                else:
                    st.error("Senha incorreta", icon=":material/error:")
