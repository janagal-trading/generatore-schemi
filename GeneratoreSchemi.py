import streamlit as st
import ezdxf
from google import genai
from PIL import Image
import json
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from datetime import datetime

st.set_page_config(page_title="Generatore Schemi Elettrici PRO", layout="wide")
st.title("⚡ Da Schizzo su Carta a Schema Elettrico CEI (PDF + CAD)")

# --- BARRA LATERALE: DATI CARTIGLIO ---
with st.sidebar:
    api_key = st.secrets.get("GEMINI_API_KEY", "")
    st.divider()
    st.header("2. Dati Cartiglio")
    ditta = st.text_input("Ditta Installatrice", "ElettroImpianti Srl")
    cliente = st.text_input("Cliente / Cantiere", "Appartamento Rossi")
    sistema = st.selectbox("Sistema", ["230V ~ 50Hz (Monofase)", "400V 3N~ 50Hz (Trifase)"])
    data_oggi = st.text_input("Data", datetime.today().strftime("%d/%m/%Y"))


# --- FUNZIONE DISEGNO PROFESSIONALE (ANTEPRIMA + PDF) ---
def crea_schema_pdf_e_anteprima(generale, df_linee):
    n_linee = max(len(df_linee), 1)
    larghezza_fig = max(11.69, n_linee * 2.2 + 3)  # Formato A4 orizzontale adattivo
    fig, ax = plt.subplots(figsize=(larghezza_fig, 8.27))

    x_max = max(280, n_linee * 55 + 60)
    y_max = 200
    ax.set_xlim(0, x_max)
    ax.set_ylim(0, y_max)
    ax.axis("off")

    # Squadratura foglio A4
    ax.add_patch(patches.Rectangle((5, 5), x_max - 10, y_max - 10, fill=False, lw=1.5, color="black"))

    # Alimentazione e Generale (DG)
    x_gen = 35
    ax.text(x_gen, 182, f"ALIM. {sistema}", fontsize=9, fontweight="bold", ha="center")
    ax.plot([x_gen, x_gen], [178, 165], color="black", lw=1.5)
    # Simbolo Sezionatore/Interruttore Generale
    ax.plot([x_gen - 4, x_gen], [165, 155], color="black", lw=1.5)
    ax.plot([x_gen - 2, x_gen + 2], [165, 165], color="black", lw=1.2)
    ax.plot([x_gen, x_gen], [155, 140], color="black", lw=1.5)
    ax.text(x_gen + 5, 158, f"DG\n{generale}", fontsize=8.5, fontweight="bold")

    # Sbarra principale di distribuzione
    x_fine_sbarra = 45 + (n_linee - 1) * 50 if n_linee > 1 else 65
    ax.plot([x_gen, x_fine_sbarra], [140, 140], color="black", lw=2)

    # Disegno singole linee con simboli CEI
    for i, riga in df_linee.iterrows():
        x = 45 + i * 50
        interr = str(riga["Interruttore"])
        utenza = str(riga["Utenza"])
        cavo = str(riga["Cavo"])

        # Calata dalla sbarra
        ax.plot([x, x], [140, 122], color="black", lw=1.2)

        # Simbolo Interruttore CEI (contatto mobile)
        ax.plot([x - 4, x], [122, 110], color="black", lw=1.5)
        ax.plot([x - 2, x + 2], [122, 122], color="black", lw=1.2)

        # Quadratino sganciatore termico + semicerchio magnetico
        ax.add_patch(patches.Rectangle((x - 5.5, 114), 3, 4, fill=False, lw=1, color="black"))

        # Toroide differenziale (se presente MTD o DIFF)
        if "MTD" in interr.upper() or "DIFF" in interr.upper() or "ID" in interr.upper():
            toroide = patches.Ellipse((x, 103), width=6, height=3.5, fill=False, lw=1.2, color="black")
            ax.add_patch(toroide)

        # Linea verso l'utenza
        ax.plot([x, x], [110, 72], color="black", lw=1.2)
        ax.plot([x - 2, x + 2], [72, 72], color="black", lw=1.5)  # Morsetto uscita

        # Testi tecnici
        ax.text(x + 4, 114, f"F{i + 1}\n{interr}", fontsize=8, fontweight="bold")
        ax.text(x + 3, 86, cavo, fontsize=7, rotation=90, color="#333333")
        ax.text(x, 62, utenza, fontsize=8.5, fontweight="bold", ha="center",
                bbox=dict(boxstyle="round,pad=0.3", facecolor="#f4f4f4", edgecolor="black", lw=0.8))

    # Cartiglio Professionale in basso a destra
    cx = x_max - 135
    ax.add_patch(patches.Rectangle((cx, 5), 130, 32, fill=False, lw=1.2, color="black"))
    ax.plot([cx, x_max - 5], [26, 26], color="black", lw=0.8)
    ax.plot([cx, x_max - 5], [15, 15], color="black", lw=0.8)
    ax.plot([cx + 85, cx + 85], [5, 26], color="black", lw=0.8)

    ax.text(cx + 3, 30, f"DITTA: {ditta}", fontsize=8.5, fontweight="bold")
    ax.text(cx + 3, 19, f"CLIENTE: {cliente}", fontsize=8)
    ax.text(cx + 3, 9, "OGGETTO: Schema Unifilare Quadro Elettrico", fontsize=7.5)
    ax.text(cx + 88, 19, f"DATA: {data_oggi}", fontsize=7.5)
    ax.text(cx + 88, 9, "TAVOLA: 01 / 01", fontsize=7.5, fontweight="bold")

    plt.tight_layout()
    fig.savefig("schema_pronto.pdf", format="pdf", bbox_inches="tight")
    return fig


# --- FUNZIONE EXPORT CAD (.DXF) ---
def crea_dxf(generale, df_linee):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_text(f"DITTA: {ditta} - CLIENTE: {cliente}", dxfattribs={"height": 4}).set_placement((10, 190))
    msp.add_text(f"GENERALE: {generale}", dxfattribs={"height": 3.5}).set_placement((10, 180))
    msp.add_line((25, 170), (25, 150))
    larghezza = max(len(df_linee) * 45, 45)
    msp.add_line((25, 150), (25 + larghezza, 150))
    for i, riga in df_linee.iterrows():
        x = 35 + i * 45
        msp.add_line((x, 150), (x, 135))
        msp.add_lwpolyline([(x - 3, 135), (x + 3, 135), (x + 3, 120), (x - 3, 120), (x - 3, 135)])
        msp.add_line((x, 120), (x, 95))
        msp.add_text(f"F{i + 1} {riga['Interruttore']}", dxfattribs={"height": 2.5}).set_placement((x + 4, 126))
        msp.add_text(str(riga['Cavo']), dxfattribs={"height": 2}).set_placement((x + 4, 105))
        msp.add_text(str(riga['Utenza']), dxfattribs={"height": 2.5}).set_placement((x - 10, 88))
    doc.saveas("schema_pronto.dxf")


# --- INTERFACCIA UTENTE ---
col_sx, col_dx = st.columns([1, 1.3])

with col_sx:
    foto = st.file_uploader("Carica la foto dello schizzo su carta", type=["jpg", "jpeg", "png"])
    if foto:
        img = Image.open(foto)
        st.image(img, caption="Schizzo caricato", use_container_width=True)
        if st.button("🔍 Analizza Foto con AI", type="primary"):
            if not api_key:
                st.error("Inserisci la Chiave API Gemini a sinistra!")
            else:
                with st.spinner("Lettura dello schema in corso..."):
                    client = genai.Client(api_key=api_key)
                    prompt = """
                    Analizza questa foto di uno schizzo elettrico. Estrai l'interruttore generale e tutte le linee.
                    Per ogni linea deduci anche una sezione cavo standard adeguata (es. FG16OR16 3G1.5 per 10A, 3G2.5 per 16A).
                    Restituisci SOLO un JSON valido così:
                    {"generale": "MT 32A", "linee": [{"Interruttore": "MTD 16A", "Cavo": "3G2.5", "Utenza": "Prese"}]}
                    """
                    risposta = client.models.generate_content(
                        model="gemini-3.5-flash-lite",
                        contents=[img, prompt]
                    )
                    pulito = risposta.text.replace("```json", "").replace("```", "").strip()
                    st.session_state["dati_schema"] = json.loads(pulito)

with col_dx:
    if "dati_schema" in st.session_state:
        st.subheader("3. Controlla e modifica i dati letti")
        gen_mod = st.text_input("Interruttore Generale", st.session_state["dati_schema"].get("generale", "MT 32A"))

        df_iniziale = pd.DataFrame(st.session_state["dati_schema"].get("linee", []))
        df_modificato = st.data_editor(df_iniziale, num_rows="dynamic", use_container_width=True)

        st.subheader("4. Anteprima Schema Professionale")
        figura = crea_schema_pdf_e_anteprima(gen_mod, df_modificato)
        st.pyplot(figura)

        crea_dxf(gen_mod, df_modificato)

        c1, c2 = st.columns(2)
        with open("schema_pronto.pdf", "rb") as f_pdf:
            c1.download_button("📄 Scarica PDF Pronto (DiCo)", f_pdf, file_name="schema_elettrico.pdf",
                               mime="application/pdf", type="primary")
        with open("schema_pronto.dxf", "rb") as f_dxf:
            c2.download_button("📐 Scarica File AutoCAD (.dxf)", f_dxf, file_name="schema_elettrico.dxf")
