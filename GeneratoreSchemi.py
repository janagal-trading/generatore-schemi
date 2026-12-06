import streamlit as st
import ezdxf
from google import genai
from PIL import Image
import json
import re
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.offsetbox import OffsetImage, AnnotationBbox
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

st.set_page_config(page_title="Generatore Schemi Elettrici CEI 64-8", layout="wide")
st.title("⚡ Progettazione Schemi Unifilari & Verifiche CEI 64-8")

with st.sidebar:
    st.header("1. Dati Azienda e Cartiglio")
    api_key = st.secrets.get("GEMINI_API_KEY", "")
    logo_file = st.file_uploader("Logo Ditta (opzionale)", type=["png", "jpg", "jpeg"])
    ditta = st.text_input("Ditta Installatrice", "ElettroImpianti Srl")
    piva_ditta = st.text_input("P.IVA / Sede", "Arzignano (VI)")
    cliente = st.text_input("Cliente / Cantiere", "Appartamento Rossi")
    sistema = st.selectbox("Sistema Elettrico", ["230V ~ 50Hz (1P+N)", "400V 3N~ 50Hz (3P+N)"])
    potenza = st.selectbox("Potenza Contrattuale", ["3 kW", "4,5 kW", "6 kW", "10 kW", "15 kW", "Altro"])
    spd_attivo = st.checkbox("Includi Scaricatore SPD Tipo 2", value=True)
    sigla_spd = st.text_input("Sigla SPD", "SPD Tipo 2 - Uc 275V") if spd_attivo else ""
    data_oggi = st.text_input("Data", datetime.today().strftime("%d/%m/%Y"))

def verifica_normativa_cei(df_linee, sistema_str):
    avvisi = []
    risultati_dv = []
    portata_cavi = {1.5: 15.5, 2.5: 21.0, 4.0: 28.0, 6.0: 36.0, 10.0: 50.0, 16.0: 68.0}
    trifase = "400V" in sistema_str
    v_nom = 400.0 if trifase else 230.0
    k_fase = 1.732 if trifase else 2.0

    if "Gruppo" in df_linee.columns:
        diff_unici = [g for g in dict.fromkeys(df_linee["Gruppo"].fillna("").tolist()) if g and g.strip().lower() != "diretto"]
        if len(diff_unici) < 2 and len(df_linee) > 2:
            avvisi.append("CEI 64-8 Cap. 37: Si consigliano almeno 2 interruttori differenziali per garantire la selettivita orizzontale.")

    for i, riga in df_linee.iterrows():
        sigla_f = f"F{i+1}"
        interr = str(riga.get("Interruttore", ""))
        cavo = str(riga.get("Cavo", ""))
        try:
            lunghezza = float(riga.get("Lunghezza_m", 15))
        except Exception:
            lunghezza = 15.0

        m_amp = re.search(r"(\d+)\s*A", interr, re.IGNORECASE)
        in_amp = float(m_amp.group(1)) if m_amp else 16.0

        m_sez = re.search(r"[xXgG]\s*(\d+(?:[.,]\d+)?)", cavo)
        sez = float(m_sez.group(1).replace(",", ".")) if m_sez else 2.5

        iz = portata_cavi.get(sez, 21.0)
        if in_amp > iz:
            avvisi.append(f"{sigla_f} ({riga.get('Utenza', '')}): Interruttore da {int(in_amp)}A troppo grande per cavo da {sez} mm2 (portata max {iz}A).")

        dv_volt = (k_fase * 0.018 * lunghezza * in_amp * 0.85) / max(sez, 0.5)
        dv_perc = round((dv_volt / v_nom) * 100, 2)
        risultati_dv.append(f"{dv_perc}%")
        if dv_perc > 4.0:
            avvisi.append(f"{sigla_f} ({riga.get('Utenza', '')}): Caduta di tensione {dv_perc}% superiore al limite consigliato del 4%.")

    return avvisi, risultati_dv
def disegna_interruttore_cei(ax, x, y_top, tipo="MT", sigla="", desc="", cavo="", num_morsetto="", dv_str=""):
    # Calata superiore
    ax.plot([x, x], [y_top, y_top - 10], color="black", lw=1.3)
    # Contatto mobile inclinato a sinistra
    ax.plot([x - 4.8, x], [y_top - 10, y_top - 22], color="black", lw=1.6)
    ax.plot([x - 2, x + 2], [y_top - 10, y_top - 10], color="black", lw=1.3)

    # Crocetta (x) CEI 60617 sul contatto fisso per interruttori automatici (MT, MTD, DG)
    if tipo in ["MT", "MTD", "DG"]:
        ax.plot([x - 1.3, x + 1.3], [y_top - 11.3, y_top - 8.7], color="black", lw=1.2)
        ax.plot([x - 1.3, x + 1.3], [y_top - 8.7, y_top - 11.3], color="black", lw=1.2)

    # Linea tratteggiata orizzontale dal centro del contatto mobile verso sinistra
    ax.plot([x - 2.4, x - 7.5], [y_top - 16, y_top - 16], color="black", lw=0.9, ls="--")

    # Caso 1: Solo Magnetotermico (MT / DG) -> Termico + Magnetico a sinistra
    if tipo in ["MT", "DG"]:
        ax.plot([x - 7.5, x - 7.5], [y_top - 12, y_top - 22], color="black", lw=1.0)
        ax.add_patch(patches.Rectangle((x - 10.5, y_top - 16), 3.0, 3.5, fill=False, lw=1.0, color="black"))
        arco = patches.Arc((x - 7.5, y_top - 19.5), 3.5, 3.2, angle=0, theta1=90, theta2=270, lw=1.0, color="black")
        ax.add_patch(arco)

    # Caso 2: Differenziale Puro (ID) -> Rettangolo "Id" a sinistra collegato al tratteggio (filo sotto libero!)
    elif tipo == "ID":
        ax.add_patch(patches.Rectangle((x - 14.5, y_top - 18.2), 7.0, 4.4, fill=True, facecolor="white", edgecolor="black", lw=1.0))
        ax.text(x - 11.0, y_top - 16.0, "Id", fontsize=6.5, fontweight="bold", ha="center", va="center")

    # Caso 3: Magnetotermico Differenziale (MTD) -> Termico + Magnetico + Rettangolo "Id" impilati a sinistra
    elif tipo == "MTD":
        ax.plot([x - 7.5, x - 7.5], [y_top - 10, y_top - 22], color="black", lw=1.0)
        ax.add_patch(patches.Rectangle((x - 10.5, y_top - 14), 3.0, 3.2, fill=False, lw=1.0, color="black"))
        arco = patches.Arc((x - 7.5, y_top - 17.2), 3.5, 3.0, angle=0, theta1=90, theta2=270, lw=1.0, color="black")
        ax.add_patch(arco)
        ax.add_patch(patches.Rectangle((x - 14.5, y_top - 23.2), 7.0, 4.2, fill=True, facecolor="white", edgecolor="black", lw=1.0))
        ax.text(x - 11.0, y_top - 21.1, "Id", fontsize=6.2, fontweight="bold", ha="center", va="center")

    # Due trattini obliqui sul filo per indicare multipolare (1P+N / 2P)
    ax.plot([x - 1.5, x + 1.5], [y_top - 4.5, y_top - 6.0], color="black", lw=0.9)
    ax.plot([x - 1.5, x + 1.5], [y_top - 6.5, y_top - 8.0], color="black", lw=0.9)

    # Testi componente a destra
    ax.text(x + 4.5, y_top - 13, sigla, fontsize=8, fontweight="bold", va="center")
    ax.text(x + 4.5, y_top - 19, desc, fontsize=6.8, va="center", color="#222222")

    # Linea verso l'utenza e morsetto
    if cavo or num_morsetto:
        ax.plot([x, x], [y_top - 22, y_top - 53], color="black", lw=1.2)
        ax.add_patch(patches.Circle((x, y_top - 53), 1.3, fill=True, color="white", ec="black", lw=1.2, zorder=5))
        ax.text(x - 2.8, y_top - 53, f"X{num_morsetto}", fontsize=6.5, ha="right", va="center")
        info_cavo = f"{cavo} (dV:{dv_str})" if dv_str else cavo
        ax.text(x + 2.8, y_top - 39, info_cavo, fontsize=6.2, rotation=90, va="center", color="#333333")

def crea_dxf_professionale(generale, df_linee, usa_spd, testo_spd):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    n_linee = max(len(df_linee), 1)
    x_max = max(297, n_linee * 50 + 80)

    msp.add_lwpolyline([(0, 0), (x_max, 0), (x_max, 210), (0, 210), (0, 0)])
    msp.add_text(f"RETE: {sistema} | P.CONTR: {potenza}", dxfattribs={"height": 3}).set_placement((15, 196))
    msp.add_line((30, 192), (30, 180))
    msp.add_line((26, 180), (30, 170))
    msp.add_line((30, 170), (30, 155))
    msp.add_text(f"DG - {generale}", dxfattribs={"height": 3}).set_placement((34, 174))

    if usa_spd:
        msp.add_line((30, 162), (60, 162))
        msp.add_line((60, 162), (60, 154))
        msp.add_lwpolyline([(57, 154), (63, 154), (63, 146), (57, 146), (57, 154)])
        msp.add_text(f"SPD: {testo_spd}", dxfattribs={"height": 2.5}).set_placement((65, 149))

    x_fine = 45 + (n_linee - 1) * 50 if n_linee > 1 else 70
    msp.add_line((30, 155), (x_fine, 155))

    for i, riga in df_linee.iterrows():
        x = 45 + i * 50
        msp.add_line((x, 155), (x, 135))
        msp.add_line((x - 4, 135), (x, 123))
        msp.add_lwpolyline([(x - 5, 132), (x - 2, 132), (x - 2, 128), (x - 5, 128), (x - 5, 132)])
        msp.add_line((x, 123), (x, 85))
        msp.add_circle((x, 85), radius=1.2)
        msp.add_text(f"F{i+1} {riga.get('Interruttore', '')}", dxfattribs={"height": 2.5}).set_placement((x + 3, 129))
        msp.add_text(f"[{riga.get('Gruppo', '')}]", dxfattribs={"height": 2}).set_placement((x - 10, 142))
        msp.add_text(f"{riga.get('Cavo', '')} ({riga.get('Lunghezza_m', 15)}m)", dxfattribs={"height": 2}).set_placement((x + 3, 102))
        msp.add_text(str(riga.get('Utenza', '')), dxfattribs={"height": 2.8}).set_placement((x - 10, 76))

    cx = x_max - 135
    msp.add_lwpolyline([(cx, 5), (x_max - 5, 5), (x_max - 5, 32), (cx, 32), (cx, 5)])
    msp.add_text(f"DITTA: {ditta} - {piva_ditta}", dxfattribs={"height": 2.8}).set_placement((cx + 3, 24))
    msp.add_text(f"CLIENTE: {cliente}", dxfattribs={"height": 2.5}).set_placement((cx + 3, 16))
    msp.add_text(f"DATA: {data_oggi} | NORMA CEI 64-8", dxfattribs={"height": 2.2}).set_placement((cx + 3, 8))
    doc.saveas("schema_cei_pronto.dxf")
def crea_report_tecnico_pdf(generale, df_linee, usa_spd, testo_spd, avvisi_cei, lista_dv):
    c = canvas.Canvas("report_tecnico_quadro.pdf", pagesize=A4)
    w, h = A4
    y = h - 45

    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, "REPORT TECNICO, CALCOLI & DISTINTA MATERIALI (CEI 64-8)")
    y -= 18
    c.setFont("Helvetica", 9.5)
    c.drawString(40, y, f"Ditta Installatrice: {ditta} ({piva_ditta})  |  Data: {data_oggi}")
    y -= 14
    c.drawString(40, y, f"Cliente / Cantiere: {cliente}  |  Riferimento: DM 37/08 - CEI 64-8")
    y -= 10
    c.line(40, y, w - 40, y)
    y -= 20

    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(40, y, "1. DATI GENERALI E VERIFICHE NORMATIVE")
    y -= 15
    c.setFont("Helvetica", 9.5)
    c.drawString(50, y, f"- Alimentazione: {sistema}  |  Potenza Contrattuale: {potenza}")
    y -= 13
    c.drawString(50, y, f"- Dispositivo Generale (DG): {generale}")
    y -= 13
    c.drawString(50, y, f"- Scaricatore SPD: {testo_spd if usa_spd else 'Assente'}")
    y -= 16

    if not avvisi_cei:
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(50, y, "ESITO VERIFICHE RAPIDE: Coordinamento cavi e cadute di tensione conformi (< 4%).")
        y -= 18
    else:
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(50, y, "NOTE DI VERIFICA TECNICA:")
        y -= 13
        c.setFont("Helvetica", 8.5)
        for avv in avvisi_cei:
            c.drawString(55, y, f"* {avv[:95]}")
            y -= 12
        y -= 6

    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(40, y, "2. DISTINTA MATERIALI (BOM)")
    y -= 15
    c.setFont("Helvetica", 9.5)
    c.drawString(50, y, f"- [1x] Dispositivo Generale: {generale}")
    y -= 13
    if usa_spd:
        c.drawString(50, y, f"- [1x] Scaricatore: {testo_spd}")
        y -= 13
    if "Gruppo" in df_linee.columns:
        for g in [x for x in dict.fromkeys(df_linee["Gruppo"].fillna("").tolist()) if x and x.lower() != "diretto"]:
            c.drawString(50, y, f"- [1x] Differenziale: {g}")
            y -= 13
    for mod_int, qta in df_linee["Interruttore"].value_counts().items():
        c.drawString(50, y, f"- [{qta}x] Interruttore Linea: {mod_int}")
        y -= 13

    y -= 14
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(40, y, "3. TABELLA CIRCUITI, CONDUTTURE E CADUTA DI TENSIONE")
    y -= 16
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(40, y, "Sigla")
    c.drawString(82, y, "Gruppo Monte")
    c.drawString(195, y, "Protezione")
    c.drawString(285, y, "Cavo")
    c.drawString(355, y, "Lungh.")
    c.drawString(395, y, "dV%")
    c.drawString(435, y, "Utenza")
    y -= 5
    c.line(40, y, w - 40, y)
    y -= 13

    c.setFont("Helvetica", 8.2)
    for i, riga in df_linee.iterrows():
        if y < 60:
            c.showPage()
            y = h - 50
        dv_txt = lista_dv[i] if i < len(lista_dv) else "-"
        c.drawString(40, y, f"F{i+1}(X{i+1})")
        c.drawString(82, y, str(riga.get("Gruppo", ""))[:22])
        c.drawString(195, y, str(riga.get("Interruttore", ""))[:18])
        c.drawString(285, y, str(riga.get("Cavo", ""))[:14])
        c.drawString(355, y, f"{riga.get('Lunghezza_m', 15)} m")
        c.drawString(395, y, dv_txt)
        c.drawString(435, y, str(riga.get("Utenza", ""))[:25])
        y -= 13

    c.setFont("Helvetica-Oblique", 7.8)
    c.drawString(40, 32, "Nota legale: Elaborato generato come supporto grafico. Verifica normativa CEI 64-8 e firma DiCo a carico dell'installatore abilitato.")
    c.save()

col_sx, col_dx = st.columns([1, 1.45])

with col_sx:
    st.subheader("1. Scegli come iniziare")
    foto = st.file_uploader("A) Carica foto schizzo su carta", type=["jpg", "jpeg", "png"])
    if foto:
        img = Image.open(foto)
        st.image(img, caption="Schizzo caricato", use_container_width=True)
        if st.button("🔍 Leggi Schizzo con AI", type="primary", use_container_width=True):
            if not api_key:
                st.error("Chiave API mancante nei Secrets!")
            else:
                with st.spinner("Lettura schema in corso..."):
                    client = genai.Client(api_key=api_key)
                    istruzioni = "Sei un progettista elettrico italiano CEI 64-8. Analizza la foto dello schizzo. Restituisci SOLO JSON puro con 'generale' (es. MT 32A 2P 6kA) e 'linee' (lista con 'Gruppo' es. ID 25A 30mA Tipo A oppure Diretto, 'Interruttore' es. MT 10A 1P+N 4.5kA, 'Cavo' es. 3G1.5 o 3G2.5, 'Lunghezza_m' numero intero stimato es. 15, 'Utenza')."
                    risposta = client.models.generate_content(model="gemini-3.5-flash-lite", contents=[img, istruzioni])
                    testo = risposta.text.strip()
                    st.session_state["dati_schema"] = json.loads(testo[testo.find("{"):testo.rfind("}") + 1])

    st.markdown("**B) Oppure carica un Modello CEI 64-8 pronto:**")
    modello_scelto = st.selectbox("Seleziona Template", [
        "Appartamento 3 kW - Livello 1 (CEI 64-8)",
        "Villetta 6 kW - Induzione + Clima + Esterno",
        "Negozio / Laboratorio Trifase 10 kW"
    ])
    if st.button("📋 Carica Modello Selezionato", use_container_width=True):
        if "3 kW" in modello_scelto:
            st.session_state["dati_schema"] = {
                "generale": "MT 32A 2P 6kA",
                "linee": [
                    {"Gruppo": "ID1 25A 30mA Tipo A", "Interruttore": "MT 10A 1P+N 4.5kA", "Cavo": "3G1.5", "Lunghezza_m": 15, "Utenza": "Luci Giorno/Notte"},
                    {"Gruppo": "ID1 25A 30mA Tipo A", "Interruttore": "MT 16A 1P+N 4.5kA", "Cavo": "3G2.5", "Lunghezza_m": 18, "Utenza": "Prese Servizi"},
                    {"Gruppo": "ID2 25A 30mA Tipo F", "Interruttore": "MT 16A 1P+N 4.5kA", "Cavo": "3G2.5", "Lunghezza_m": 12, "Utenza": "Prese Cucina / Frigo"},
                    {"Gruppo": "ID2 25A 30mA Tipo F", "Interruttore": "MT 16A 1P+N 4.5kA", "Cavo": "3G2.5", "Lunghezza_m": 14, "Utenza": "Lavatrice / Bagno"},
                ]
            }
        elif "6 kW" in modello_scelto:
            st.session_state["dati_schema"] = {
                "generale": "MT 40A 2P 6kA",
                "linee": [
                    {"Gruppo": "ID1 40A 30mA Tipo A", "Interruttore": "MT 10A 1P+N 4.5kA", "Cavo": "3G1.5", "Lunghezza_m": 20, "Utenza": "Luci Interne"},
                    {"Gruppo": "ID1 40A 30mA Tipo A", "Interruttore": "MT 16A 1P+N 4.5kA", "Cavo": "3G2.5", "Lunghezza_m": 22, "Utenza": "Prese 16A"},
                    {"Gruppo": "ID2 40A 30mA Tipo F", "Interruttore": "MT 25A 2P 6kA", "Cavo": "3G4", "Lunghezza_m": 15, "Utenza": "Piano Induzione"},
                    {"Gruppo": "ID2 40A 30mA Tipo F", "Interruttore": "MT 16A 1P+N 4.5kA", "Cavo": "3G2.5", "Lunghezza_m": 18, "Utenza": "Climatizzatore"},
                    {"Gruppo": "Diretto", "Interruttore": "MTD 16A 30mA Tipo A", "Cavo": "3G2.5", "Lunghezza_m": 25, "Utenza": "Luci/Prese Esterno"},
                ]
            }
        else:
            st.session_state["dati_schema"] = {
                "generale": "MT 32A 4P 6kA",
                "linee": [
                    {"Gruppo": "ID1 25A 30mA 2P Tipo A", "Interruttore": "MT 10A 1P+N 6kA", "Cavo": "3G1.5", "Lunghezza_m": 20, "Utenza": "Illuminazione Sala"},
                    {"Gruppo": "ID1 25A 30mA 2P Tipo A", "Interruttore": "MT 16A 1P+N 6kA", "Cavo": "3G2.5", "Lunghezza_m": 20, "Utenza": "Prese Banco / Cassa"},
                    {"Gruppo": "ID2 40A 30mA 4P Tipo F", "Interruttore": "MT 20A 4P 6kA", "Cavo": "5G4", "Lunghezza_m": 25, "Utenza": "Forno / Macchinari 400V"},
                ]
            }

with col_dx:
    if "dati_schema" in st.session_state:
        st.subheader("2. Verifica Tabella e Controllo Normativo CEI")
        gen_mod = st.text_input("Dispositivo Generale (DG)", st.session_state["dati_schema"].get("generale", "MT 32A 2P"))

        df_iniziale = pd.DataFrame(st.session_state["dati_schema"].get("linee", []))
        if "Lunghezza_m" not in df_iniziale.columns:
            df_iniziale["Lunghezza_m"] = 15
        df_modificato = st.data_editor(df_iniziale, num_rows="dynamic", use_container_width=True)

        avvisi_cei, lista_dv = verifica_normativa_cei(df_modificato, sistema)
        if not avvisi_cei:
            st.success("✅ Verifiche CEI 64-8 superate: coordinamento cavi e cadute di tensione (< 4%) regolari.")
        else:
            for avv in avvisi_cei:
                st.warning(f"⚠️ {avv}")

        st.subheader("3. Tavola Grafica CEI & Download Documenti")
        figura = crea_schema_professionale(gen_mod, df_modificato, spd_attivo, sigla_spd, logo_file, lista_dv)
        st.pyplot(figura)

        crea_dxf_professionale(gen_mod, df_modificato, spd_attivo, sigla_spd)
        crea_report_tecnico_pdf(gen_mod, df_modificato, spd_attivo, sigla_spd, avvisi_cei, lista_dv)

        c1, c2, c3 = st.columns(3)
        with open("schema_cei_pronto.pdf", "rb") as f_pdf:
            c1.download_button("📄 Schema PDF (DiCo)", f_pdf, file_name="schema_elettrico_cei.pdf", mime="application/pdf", type="primary", use_container_width=True)
        with open("report_tecnico_quadro.pdf", "rb") as f_rep:
            c2.download_button("📑 Report + Distinta BOM", f_rep, file_name="report_tecnico_cei.pdf", mime="application/pdf", use_container_width=True)
        with open("schema_cei_pronto.dxf", "rb") as f_dxf:
            c3.download_button("📐 File AutoCAD (.dxf)", f_dxf, file_name="schema_elettrico_cei.dxf", use_container_width=True)

        st.caption("Nota legale: Questo sistema e uno strumento di supporto grafico e di pre-dimensionamento. La verifica progettuale finale secondo norma CEI 64-8 e la firma della Dichiarazione di Conformita (DM 37/08) restano in capo all'installatore abilitato.")
