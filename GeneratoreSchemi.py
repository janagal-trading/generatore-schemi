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
    # Calata superiore su filo unico (standard ACCA / Electro Graphics)
    ax.plot([x, x], [y_top, y_top - 10], color="black", lw=1.3)

    # Contatto mobile inclinato a sinistra
    ax.plot([x - 4.8, x], [y_top - 10, y_top - 22], color="black", lw=1.6)
    ax.plot([x - 2.2, x + 2.2], [y_top - 10, y_top - 10], color="black", lw=1.2)

    # Crocetta (x) sul contatto fisso per interruttori automatici (MT, MTD, DG)
    if tipo in ["MT", "MTD", "DG"]:
        ax.plot([x - 1.3, x + 1.3], [y_top - 11.3, y_top - 8.7], color="black", lw=1.2)
        ax.plot([x - 1.3, x + 1.3], [y_top - 8.7, y_top - 11.3], color="black", lw=1.2)

    # Linea tratteggiata orizzontale dal centro del contatto mobile verso sinistra
    ax.plot([x - 2.4, x - 7.5], [y_top - 16, y_top - 16], color="black", lw=0.9, ls="--")

    # 1. Magnetotermico (MT / DG): Termico + Magnetico impilati a sinistra
    if tipo in ["MT", "DG"]:
        ax.plot([x - 7.5, x - 7.5], [y_top - 11.5, y_top - 21.5], color="black", lw=1.0)
        ax.add_patch(patches.Rectangle((x - 10.7, y_top - 15.5), 3.2, 3.6, fill=True, facecolor="white", edgecolor="black", lw=1.0))
        arco = patches.Arc((x - 7.5, y_top - 19.0), 3.6, 3.4, angle=0, theta1=90, theta2=270, lw=1.0, color="black")
        ax.add_patch(arco)

    # 2. Differenziale Puro (ID): Rettangolo "Id" a sinistra collegato dal tratteggio
    elif tipo == "ID":
        ax.add_patch(patches.Rectangle((x - 14.2, y_top - 18.2), 6.7, 4.4, fill=True, facecolor="white", edgecolor="black", lw=1.0))
        ax.text(x - 10.85, y_top - 16.0, "Id", fontsize=6.5, fontweight="bold", ha="center", va="center")

    # 3. Magnetotermico Differenziale (MTD): Termico + Magnetico + Rettangolo "Id" impilati a sinistra (identico a foto ACCA)
    elif tipo == "MTD":
        ax.plot([x - 7.5, x - 7.5], [y_top - 10.5, y_top - 25.0], color="black", lw=1.0)
        ax.add_patch(patches.Rectangle((x - 10.7, y_top - 14.2), 3.2, 3.4, fill=True, facecolor="white", edgecolor="black", lw=1.0))
        arco = patches.Arc((x - 7.5, y_top - 17.5), 3.5, 3.2, angle=0, theta1=90, theta2=270, lw=1.0, color="black")
        ax.add_patch(arco)
        ax.add_patch(patches.Rectangle((x - 14.2, y_top - 25.2), 6.7, 4.2, fill=True, facecolor="white", edgecolor="black", lw=1.0))
        ax.text(x - 10.85, y_top - 23.1, "Id", fontsize=6.2, fontweight="bold", ha="center", va="center")

    # Testi componente a destra
    ax.text(x + 4.2, y_top - 13, sigla, fontsize=8, fontweight="bold", va="center")
    ax.text(x + 4.2, y_top - 19, desc, fontsize=6.6, va="center", color="#222222")

    # Linea verso l'utenza con trattini numero conduttori (///) + morsetto + freccia uscita
    if cavo or num_morsetto:
        ax.plot([x, x], [y_top - 22, y_top - 53], color="black", lw=1.2)
        # 3 trattini obliqui conduttori (Fase, Neutro, Terra) in basso come Electro Graphics
        for dy in (42, 44, 46):
            ax.plot([x - 1.6, x + 1.6], [y_top - dy - 0.8, y_top - dy + 0.8], color="black", lw=0.85)
        # Morsetto uscita
        ax.add_patch(patches.Circle((x, y_top - 53), 1.3, fill=True, color="white", ec="black", lw=1.2, zorder=5))
        ax.text(x - 2.8, y_top - 53, f"X{num_morsetto}", fontsize=6.5, ha="right", va="center")
        info_cavo = f"{cavo} (dV:{dv_str})" if dv_str else cavo
        ax.text(x + 2.8, y_top - 36, info_cavo, fontsize=6.0, rotation=90, va="center", color="#333333")

def crea_schema_professionale(generale, df_linee, usa_spd, testo_spd, img_logo, lista_dv):
    df = df_linee.copy()
    if "Gruppo" not in df.columns:
        df["Gruppo"] = "ID 25A 30mA Tipo A"
    df["Gruppo"] = df["Gruppo"].fillna("Diretto").replace("", "Diretto")

    n_linee = max(len(df), 1)
    passo_x = 56
    x_start_linee = 98 if usa_spd else 60
    x_max = max(297, x_start_linee + n_linee * passo_x + 45)
    y_max = 210

    fig, ax = plt.subplots(figsize=(x_max / 25.4, y_max / 25.4))
    ax.set_xlim(0, x_max)
    ax.set_ylim(0, y_max)
    ax.axis("off")

    ax.add_patch(patches.Rectangle((6, 6), x_max - 12, y_max - 12, fill=False, lw=1.6, color="black"))
    ax.add_patch(patches.Rectangle((8, 8), x_max - 16, y_max - 16, fill=False, lw=0.6, color="black"))

    x_gen = 34
    ax.text(x_gen, 195, f"RETE {sistema}\nP. Contr: {potenza}", fontsize=7.8, fontweight="bold", ha="center", va="top")
    ax.plot([x_gen, x_gen], [183, 176], color="black", lw=1.6)

    disegna_interruttore_cei(ax, x_gen, 176, tipo="DG", sigla="DG", desc=generale)
    ax.plot([x_gen, x_gen], [154, 144], color="black", lw=1.6)

    if usa_spd:
        x_spd = 66
        ax.plot([x_gen, x_spd], [148, 148], color="black", lw=1.2)
        ax.plot([x_spd, x_spd], [148, 141], color="black", lw=1.2)
        ax.add_patch(patches.Rectangle((x_spd - 4, 129), 8, 12, fill=True, facecolor="white", edgecolor="black", lw=1.2))
        ax.annotate("", xy=(x_spd, 130.5), xytext=(x_spd, 139.5), arrowprops=dict(arrowstyle="->", lw=1.2, color="black"))
        ax.text(x_spd + 5.5, 136, f"SPD\n{testo_spd}", fontsize=6.4, va="center")
        ax.plot([x_spd, x_spd], [129, 123], color="black", lw=1.2)
        ax.plot([x_spd - 4, x_spd + 4], [123, 123], color="black", lw=1.3)
        ax.plot([x_spd - 2.5, x_spd + 2.5], [121.3, 121.3], color="black", lw=1.1)
        ax.plot([x_spd - 1, x_spd + 1], [119.6, 119.6], color="black", lw=1.0)

    gruppi_ordinati = list(dict.fromkeys(df["Gruppo"].tolist()))
    x_corrente = x_start_linee
    y_sbarra_gen = 144
    y_sbarra_grp = 109
    punti_sbarra_gen = [x_gen]
    indice_linea = 1

    for idx_g, nome_gruppo in enumerate(gruppi_ordinati):
        sotto_df = df[df["Gruppo"] == nome_gruppo]
        n_sub = len(sotto_df)
        x_inizio_grp = x_corrente
        x_fine_grp = x_corrente + (n_sub - 1) * passo_x
        x_centro_grp = (x_inizio_grp + x_fine_grp) / 2

        punti_sbarra_gen.append(x_centro_grp)

        if nome_gruppo.strip().lower() != "diretto":
            disegna_interruttore_cei(ax, x_centro_grp, y_sbarra_gen, tipo="ID",
                                     sigla=f"ID{idx_g+1}", desc=nome_gruppo)
            ax.plot([x_centro_grp, x_centro_grp], [y_sbarra_gen - 22, y_sbarra_grp], color="black", lw=1.4)
            if n_sub > 1:
                ax.plot([x_inizio_grp, x_fine_grp], [y_sbarra_grp, y_sbarra_grp], color="black", lw=2)
        else:
            for k in range(n_sub):
                xk = x_inizio_grp + k * passo_x
                ax.plot([xk, xk], [y_sbarra_gen, y_sbarra_grp], color="black", lw=1.2)
                punti_sbarra_gen.append(xk)

        for _, riga in sotto_df.iterrows():
            interr = str(riga.get("Interruttore", "MT 16A"))
            cavo = str(riga.get("Cavo", "3G2.5"))
            utenza = str(riga.get("Utenza", f"Linea {indice_linea}"))
            dv_val = lista_dv[indice_linea - 1] if indice_linea - 1 < len(lista_dv) else ""
            tipo_int = "MTD" if ("MTD" in interr.upper() or "DIFF" in interr.upper()) else "MT"

            disegna_interruttore_cei(ax, x_corrente, y_sbarra_grp, tipo=tipo_int,
                                     sigla=f"F{indice_linea}", desc=interr,
                                     cavo=cavo, num_morsetto=str(indice_linea), dv_str=dv_val)

            ax.text(x_corrente, 50, utenza, fontsize=7.6, fontweight="bold", ha="center", va="top",
                    bbox=dict(boxstyle="round,pad=0.35", facecolor="#f7f9fc", edgecolor="black", lw=0.8))

            x_corrente += passo_x
            indice_linea += 1

        x_corrente += 12

    ax.plot([min(punti_sbarra_gen), max(punti_sbarra_gen)], [y_sbarra_gen, y_sbarra_gen], color="black", lw=2.2)

    cw = 152
    ch = 28
    cx = x_max - 8 - cw
    cy = 8
    ax.add_patch(patches.Rectangle((cx, cy), cw, ch, fill=True, facecolor="white", edgecolor="black", lw=1.2))
    ax.plot([cx, cx + cw], [cy + 19, cy + 19], color="black", lw=0.8)
    ax.plot([cx, cx + cw], [cy + 9.5, cy + 9.5], color="black", lw=0.8)
    ax.plot([cx + 102, cx + 102], [cy, cy + 19], color="black", lw=0.8)

    offset_testo_x = cx + 3
    if img_logo is not None:
        img_pil = Image.open(img_logo)
        img_pil.thumbnail((80, 35))
        imagebox = OffsetImage(img_pil, zoom=0.55)
        ab = AnnotationBbox(imagebox, (cx + 15, cy + 23.5), frameon=False)
        ax.add_artist(ab)
        offset_testo_x = cx + 32

    ax.text(offset_testo_x, cy + 23.5, f"{ditta} - {piva_ditta}", fontsize=8, fontweight="bold", va="center")
    ax.text(cx + 3, cy + 14.2, f"CLIENTE: {cliente}", fontsize=7.5, va="center")
    ax.text(cx + 3, cy + 4.8, "TAVOLA: Schema Unifilare CEI 64-8 (Supporto Grafico)", fontsize=6.6, va="center")
    ax.text(cx + 105, cy + 14.2, f"DATA: {data_oggi}", fontsize=7, va="center")
    ax.text(cx + 105, cy + 4.8, "FOGLIO: 01 / 01", fontsize=7.5, fontweight="bold", va="center")
    plt.tight_layout()
    fig.savefig("schema_cei_pronto.pdf", format="pdf", bbox_inches="tight")
    return fig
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
                    istruzioni = "Sei un progettista elettrico italiano CEI 64-8. Analizza questa foto. Distingui con attenzione tra MT (solo magnetotermico), ID (differenziale puro) e MTD (magnetotermico differenziale, se vedi il rettangolo Id o toroide). Restituisci SOLO JSON puro con 'generale' (es. MT 32A 2P 6kA) e 'linee' (lista con 'Gruppo' es. ID 25A 30mA Tipo A oppure Diretto se il ramo ha gia un MTD, 'Interruttore' es. MT 10A 1P+N 4.5kA oppure MTD 16A 30mA Tipo A, 'Cavo' es. 3G1.5 o 3G2.5, 'Lunghezza_m' numero intero es. 15, 'Utenza')."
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
