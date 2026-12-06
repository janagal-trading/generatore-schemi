import streamlit as st
import ezdxf
from google import genai
from PIL import Image
import json
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.offsetbox import OffsetImage, AnnotationBbox
from datetime import datetime

st.set_page_config(page_title="Generatore Schemi Elettrici CEI", layout="wide")
st.title("⚡ Generatore Professionale Schemi Unifilari (CEI 64-8)")

# --- BARRA LATERALE: IMPOSTAZIONI E CARTIGLIO ---
with st.sidebar:
    st.header("1. Dati Azienda e Cartiglio")
    api_key = st.secrets.get("GEMINI_API_KEY", "")
    logo_file = st.file_uploader("Carica Logo Ditta (opzionale)", type=["png", "jpg", "jpeg"])
    ditta = st.text_input("Ditta Installatrice", "ElettroImpianti Srl")
    piva_ditta = st.text_input("P.IVA / Indirizzo Ditta", "Vicenza (VI)")
    cliente = st.text_input("Cliente / Cantiere", "Appartamento Rossi")
    sistema = st.selectbox("Sistema Elettrico", ["230V ~ 50Hz (1P+N)", "400V 3N~ 50Hz (3P+N)"])
    potenza = st.selectbox("Potenza Contrattuale", ["3 kW", "4,5 kW", "6 kW", "10 kW", "15 kW", "Altro"])
    spd_attivo = st.checkbox("Includi Scaricatore SPD Tipo 2", value=True)
    sigla_spd = st.text_input("Sigla SPD", "SPD Tipo 2 - Uc 275V") if spd_attivo else ""
    data_oggi = st.text_input("Data", datetime.today().strftime("%d/%m/%Y"))

# --- FUNZIONE DISEGNO SIMBOLI CEI ---
def disegna_interruttore_cei(ax, x, y_top, tipo="MT", sigla="", desc="", cavo="", num_morsetto=""):
    ax.plot([x, x], [y_top, y_top - 10], color="black", lw=1.3)
    ax.plot([x - 4.5, x], [y_top - 10, y_top - 22], color="black", lw=1.6)
    ax.plot([x - 2, x + 2], [y_top - 10, y_top - 10], color="black", lw=1.3)

    if tipo in ["MT", "MTD", "DG"]:
        ax.add_patch(patches.Rectangle((x - 5.5, y_top - 18), 3.2, 4, fill=False, lw=1.1, color="black"))
        arco = patches.Arc((x - 3.9, y_top - 19.5), 3.2, 3, angle=0, theta1=90, theta2=270, lw=1.1, color="black")
        ax.add_patch(arco)

    if tipo in ["ID", "MTD"]:
        toroide = patches.Ellipse((x, y_top - 28), width=7, height=3.8, fill=False, lw=1.2, color="black")
        ax.add_patch(toroide)
        ax.plot([x - 3.5, x - 6.5], [y_top - 28, y_top - 28], color="black", lw=1, ls="--")
        ax.plot([x - 6.5, x - 6.5], [y_top - 28, y_top - 16], color="black", lw=1, ls="--")

    ax.text(x + 3.5, y_top - 14, sigla, fontsize=8, fontweight="bold", va="center")
    ax.text(x + 3.5, y_top - 20, desc, fontsize=7.2, va="center", color="#222222")

    if cavo or num_morsetto:
        ax.plot([x, x], [y_top - 22, y_top - 58], color="black", lw=1.2)
        ax.add_patch(patches.Circle((x, y_top - 58), 1.3, fill=True, color="white", ec="black", lw=1.2, zorder=5))
        ax.text(x - 3, y_top - 58, f"X{num_morsetto}", fontsize=6.5, ha="right", va="center")
        ax.text(x + 2.8, y_top - 42, cavo, fontsize=6.8, rotation=90, va="center", color="#333333")

# --- FUNZIONE GENERAZIONE TAVOLA A4/A3 ---
def crea_schema_professionale(generale, df_linee, usa_spd, testo_spd, img_logo):
    df = df_linee.copy()
    if "Gruppo" not in df.columns:
        df["Gruppo"] = "Diff. 1 - ID 25A 30mA Tipo A"
    df["Gruppo"] = df["Gruppo"].fillna("Diretto").replace("", "Diretto")

    n_linee = max(len(df), 1)
    passo_x = 52
    x_max = max(297, n_linee * passo_x + 95)
    y_max = 210

    fig, ax = plt.subplots(figsize=(x_max / 25.4, y_max / 25.4))
    ax.set_xlim(0, x_max)
    ax.set_ylim(0, y_max)
    ax.axis("off")

    ax.add_patch(patches.Rectangle((6, 6), x_max - 12, y_max - 12, fill=False, lw=1.6, color="black"))
    ax.add_patch(patches.Rectangle((8, 8), x_max - 16, y_max - 16, fill=False, lw=0.6, color="black"))

    x_gen = 36
    ax.text(x_gen, 193, f"RETE {sistema}\nP. Contr: {potenza}", fontsize=8, fontweight="bold", ha="center", va="top")
    ax.plot([x_gen, x_gen], [181, 174], color="black", lw=1.6)

    disegna_interruttore_cei(ax, x_gen, 174, tipo="DG", sigla="DG", desc=generale)
    ax.plot([x_gen, x_gen], [152, 142], color="black", lw=1.6)

    if usa_spd:
        x_spd = x_gen + 38
        ax.plot([x_gen, x_spd], [147, 147], color="black", lw=1.2)
        ax.plot([x_spd, x_spd], [147, 141], color="black", lw=1.2)
        ax.add_patch(patches.Rectangle((x_spd - 4, 131), 8, 10, fill=False, lw=1.2, color="black"))
        ax.text(x_spd, 136, "SPD", fontsize=6.5, fontweight="bold", ha="center", va="center")
        ax.text(x_spd + 5.5, 136, testo_spd, fontsize=6.8, va="center")
        ax.plot([x_spd, x_spd], [131, 125], color="black", lw=1.2)
        ax.plot([x_spd - 4, x_spd + 4], [125, 125], color="black", lw=1.3)
        ax.plot([x_spd - 2.5, x_spd + 2.5], [123.3, 123.3], color="black", lw=1.1)
        ax.plot([x_spd - 1, x_spd + 1], [121.6, 121.6], color="black", lw=1)

    gruppi_ordinati = list(dict.fromkeys(df["Gruppo"].tolist()))
    x_corrente = 52
    y_sbarra_gen = 142
    y_sbarra_grp = 106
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
            tipo_int = "MTD" if ("MTD" in interr.upper() or "DIFF" in interr.upper()) else "MT"

            disegna_interruttore_cei(ax, x_corrente, y_sbarra_grp, tipo=tipo_int,
                                     sigla=f"F{indice_linea}", desc=interr,
                                     cavo=cavo, num_morsetto=str(indice_linea))

            ax.text(x_corrente, 41, utenza, fontsize=7.8, fontweight="bold", ha="center", va="top",
                    bbox=dict(boxstyle="round,pad=0.35", facecolor="#f7f9fc", edgecolor="black", lw=0.8))

            x_corrente += passo_x
            indice_linea += 1

        x_corrente += 10

    ax.plot([min(punti_sbarra_gen), max(punti_sbarra_gen)], [y_sbarra_gen, y_sbarra_gen], color="black", lw=2.2)

    cw = 148
    ch = 30
    cx = x_max - 8 - cw
    cy = 8
    ax.add_patch(patches.Rectangle((cx, cy), cw, ch, fill=True, facecolor="white", edgecolor="black", lw=1.2))
    ax.plot([cx, cx + cw], [cy + 20, cy + 20], color="black", lw=0.8)
    ax.plot([cx, cx + cw], [cy + 10, cy + 10], color="black", lw=0.8)
    ax.plot([cx + 98, cx + 98], [cy, cy + 20], color="black", lw=0.8)

    offset_testo_x = cx + 3
    if img_logo is not None:
        img_pil = Image.open(img_logo)
        img_pil.thumbnail((80, 35))
        imagebox = OffsetImage(img_pil, zoom=0.55)
        ab = AnnotationBbox(imagebox, (cx + 15, cy + 25), frameon=False)
        ax.add_artist(ab)
        offset_testo_x = cx + 32

    ax.text(offset_testo_x, cy + 25, f"{ditta} - {piva_ditta}", fontsize=8, fontweight="bold", va="center")
    ax.text(cx + 3, cy + 15, f"CLIENTE: {cliente}", fontsize=7.5, va="center")
    ax.text(cx + 3, cy + 5, "TAVOLA: Schema Unifilare Quadro (Norma CEI 64-8)", fontsize=7, va="center")
    ax.text(cx + 101, cy + 15, f"DATA: {data_oggi}", fontsize=7, va="center")
    ax.text(cx + 101, cy + 5, "FOGLIO: 01 / 01", fontsize=7.5, fontweight="bold", va="center")

    plt.tight_layout()
    fig.savefig("schema_cei_pronto.pdf", format="pdf", bbox_inches="tight")
    return fig

# --- FUNZIONE EXPORT CAD (.DXF) ---
def crea_dxf(generale, df_linee):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_text(f"DITTA: {ditta} | CLIENTE: {cliente} | {sistema}", dxfattribs={"height": 4}).set_placement((10, 195))
    msp.add_text(f"DG: {generale}", dxfattribs={"height": 3.5}).set_placement((10, 185))
    msp.add_line((25, 175), (25, 155))
    larghezza = max(len(df_linee) * 50, 50)
    msp.add_line((25, 155), (25 + larghezza, 155))

    for i, riga in df_linee.iterrows():
        x = 35 + i * 50
        msp.add_line((x, 155), (x, 140))
        msp.add_lwpolyline([(x-3, 140), (x+3, 140), (x+3, 125), (x-3, 125), (x-3, 140)])
        msp.add_line((x, 125), (x, 95))
        msp.add_text(f"[{riga.get('Gruppo', '')}]", dxfattribs={"height": 2}).set_placement((x - 10, 144))
        msp.add_text(f"F{i+1} {riga.get('Interruttore', '')}", dxfattribs={"height": 2.5}).set_placement((x + 4, 131))
        msp.add_text(str(riga.get('Cavo', '')), dxfattribs={"height": 2}).set_placement((x + 4, 108))
        msp.add_text(str(riga.get('Utenza', '')), dxfattribs={"height": 2.5}).set_placement((x - 10, 88))
    doc.saveas("schema_cei_pronto.dxf")

# --- INTERFACCIA PRINCIPALE ---
col_sx, col_dx = st.columns([1, 1.4])

with col_sx:
    st.subheader("1. Carica Schizzo o Parti da Zero")
    foto = st.file_uploader("Scatta o carica la foto dello schizzo", type=["jpg", "jpeg", "png"])
    if foto:
        img = Image.open(foto)
        st.image(img, caption="Schizzo caricato", use_container_width=True)
        if st.button("🔍 Leggi Schizzo con AI", type="primary", use_container_width=True):
            if not api_key:
                st.error("Chiave API non configurata nei Secrets!")
            else:
