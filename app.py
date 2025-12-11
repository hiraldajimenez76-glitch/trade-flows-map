# app.py
"""
Mapa interactivo de flujos comerciales — Streamlit
Grupo 3 — NRC: 27028

Características principales (configuración solicitada):
- Selector de año (2022, 2023, 2024)
- "Todos los productos (TOP 10 por país)": calcula los 10 productos más importantes por país
- Mapa mundial interactivo (Plotly) con líneas de flujo: grosor según valor
- Hover muestra: exportador → importador, producto y valor
- Encabezado fijo "Grupo 3 — NRC: 27028"
- Fuente: UN Comtrade (API) o CSV propio
- Exportar el mapa a HTML descargable

Notas importantes:
- La API pública de UN Comtrade puede tener límites de respuesta por consulta. Si la API no devuelve detalles por producto, la app pedirá subir un CSV con los flujos ya descargados.
- Para cobertura completa de países (coordenadas), sube un CSV con country, lat, lon. Si no se sube, la app usa un mapeo incorporado para los principales países.
"""

import streamlit as st
import pandas as pd
import requests
import math
import plotly.graph_objects as go
from io import BytesIO

st.set_page_config(layout="wide", page_title="Flujos Comerciales — Grupo 3")

# ---------------------------
# Header
# ---------------------------
st.markdown("<h1 style='text-align:center'>Grupo 3 — NRC: 27028</h1>", unsafe_allow_html=True)
st.markdown("#### Mapa interactivo de flujos comerciales internacionales (2022 - 2024)")
st.write("Selecciona año. Mostraré los **10 productos más importantes por país** (por valor) cuando haya datos disponibles.")

# ---------------------------
# User options
# ---------------------------
col1, col2 = st.columns([1,1])
with col1:
    year = st.selectbox("Año", [2022, 2023, 2024], index=1)
with col2:
    fuente = st.radio("Fuente de datos", ["UN Comtrade (API)", "Subir CSV propio"], index=0)

st.write("---")

# ---------------------------
# Built-in coordinates (centroids) for principales países
# ---------------------------
BUILTIN_COORDS = {
    "China": {"lat":39.916667, "lon":116.383333},
    "United States": {"lat":38.9072, "lon":-77.0369},
    "Germany": {"lat":52.516667, "lon":13.383333},
    "France": {"lat":48.8566, "lon":2.3522},
    "Brazil": {"lat":-15.793889, "lon":-47.882778},
    "India": {"lat":28.613939, "lon":77.209021},
    "United Kingdom": {"lat":51.5074, "lon":-0.1278},
    "South Africa": {"lat":-25.746111, "lon":28.188056},
    "Japan": {"lat":35.6895, "lon":139.69171},
    "Mexico": {"lat":19.432608, "lon":-99.133209},
    "Canada": {"lat":45.4215, "lon":-75.6972},
    "Australia": {"lat":-35.2809, "lon":149.1300},
    "Russia": {"lat":55.7558, "lon":37.6173},
    "South Korea": {"lat":37.5665, "lon":126.9780},
    "Italy": {"lat":41.9028, "lon":12.4964},
    "Spain": {"lat":40.4168, "lon":-3.7038},
    "Netherlands": {"lat":52.3676, "lon":4.9041},
    "Belgium": {"lat":50.8503, "lon":4.3517},
    "Turkey": {"lat":39.9255, "lon":32.8669},
    "Saudi Arabia": {"lat":24.7136, "lon":46.6753},
    "United Arab Emirates": {"lat":24.4539, "lon":54.3773},
    "Argentina": {"lat":-34.6037, "lon":-58.3816},
    "Chile": {"lat":-33.4489, "lon":-70.6693},
    "Indonesia": {"lat":-6.1751, "lon":106.8650},
    "Vietnam": {"lat":21.0278, "lon":105.8342},
    "Thailand": {"lat":13.7563, "lon":100.5018},
    "Nigeria": {"lat":9.0765, "lon":7.3986},
    "Egypt": {"lat":30.0444, "lon":31.2357},
    "Poland": {"lat":52.2297, "lon":21.0122},
}

# Optional upload of coordinates for full coverage
coords_upload = None
if fuente == "Subir CSV propio":
    st.info("Sube un CSV con columnas: exporter, importer, product, value, year (y opcionalmente un CSV separado con country,lat,lon)")
    uploaded = st.file_uploader("Sube tu CSV de flujos (exporter, importer, product, value, year)", type=["csv"], accept_multiple_files=False)
    coords_file = st.file_uploader("Opcional: sube CSV de coordenadas (country, lat, lon)", type=["csv"], accept_multiple_files=False)
    if coords_file is not None:
        try:
            coords_df = pd.read_csv(coords_file)
            coords_upload = {r['country']: {"lat": float(r['lat']), "lon": float(r['lon'])} for _, r in coords_df.iterrows()}
            st.success("Archivo de coordenadas cargado.")
        except Exception as e:
            st.error("Error leyendo archivo de coordenadas: " + str(e))

# ---------------------------
# UN Comtrade query function (simplificada)
# ---------------------------
@st.cache_data(show_spinner=False)
def query_un_comtrade(reporter="all", partner="all", year=2023, commodity="TOTAL", flow="1", max_rec=5000):
    """
    Consulta simplificada a UN Comtrade preview endpoint.
    commodity: 'TOTAL' o código HS (ej. '87' para vehículos). Para obtener datos por producto, intentamos usar cmdCode='ALL' o 'TOTAL'
    flow: '1' export, '2' import
    """
    base = "https://comtradeapi.un.org/public/v1/preview"
    params = {
        "reporterCode": reporter,
        "partnerCode": partner,
        "cmdCode": commodity,
        "freq": "A",
        "year": str(year),
        "flowCode": flow,
        "max": str(max_rec)
    }
    try:
        r = requests.get(base, params=params, timeout=60)
        r.raise_for_status()
        j = r.json()
        if "dataset" in j:
            df = pd.json_normalize(j["dataset"])
            return df
        else:
            return pd.DataFrame()
    except Exception as e:
        st.warning("No se pudo obtener datos desde UN Comtrade: " + str(e))
        return pd.DataFrame()

# ---------------------------
# Build flows DataFrame
# ---------------------------
df_flows = pd.DataFrame()
if fuente == "UN Comtrade (API)":
    st.info("Intentando obtener datos reales desde UN Comtrade. Esto puede tardar y la API puede limitar resultados.")
    # Petición inicial: commodity=TOTAL para intentar obtener registros por producto (cmdDescE)
    raw = query_un_comtrade(year=year, commodity="TOTAL", flow="1", max_rec=5000)
    if raw.empty:
        st.warning("No se obtuvieron datos desde la API. Si la API falla por límites, sube un CSV con los flujos.")
    else:
        # Intentamos usar columnas esperadas: rtTitle (reporter), ptTitle (partner), TradeValue, cmdDescE
        if set(['rtTitle','ptTitle','TradeValue']).issubset(raw.columns):
            tmp = raw.rename(columns={"rtTitle":"exporter","ptTitle":"importer","TradeValue":"value","cmdDescE":"product"})
            # Si no existe 'product' (cmdDescE), trataremos por CommodityCode si existe
            if 'product' not in tmp.columns or tmp['product'].isna().all():
                if 'cmdCode' in tmp.columns:
                    tmp['product'] = tmp['cmdCode'].astype(str)
                else:
                    tmp['product'] = 'Unknown'

            tmp['value'] = pd.to_numeric(tmp['value'], errors='coerce').fillna(0)
            # Agrupar por exporter-product-importer y sumar valores
            grouped = tmp.groupby(['exporter','product','ptTitle'], as_index=False).agg({'value':'sum'})
            grouped = grouped.rename(columns={'ptTitle':'importer'})

            # Para cada exportador, quedarse con TOP 10 productos por suma de valor (independiente del importador)
            top_products = (grouped.groupby(['exporter','product'], as_index=False).agg({'value':'sum'})
                            .sort_values(['exporter','value'], ascending=[True,False]))

            # Obtener top 10 por exporter
            top10_list = top_products.groupby('exporter').head(10).reset_index(drop=True)
            # Filtrar 'grouped' para quedarnos solo con los productos top10 por exportador
            merged = pd.merge(grouped, top10_list[['exporter','product']], on=['exporter','product'], how='inner')
            # Ordenar y tomar top N global para visualizar
            merged = merged.sort_values('value', ascending=False).head(1000)
            merged = merged[['exporter','importer','product','value']]
            df_flows = merged.copy()
        else:
            st.warning("La respuesta de la API no contiene las columnas esperadas (rtTitle/ptTitle/TradeValue). Pide subir CSV si quieres datos por producto.")

else:
    # Subida CSV por usuario
    uploaded = st.file_uploader("Sube tu CSV de flujos (exporter, importer, product, value, year)")
    if uploaded is not None:
        try:
            df = pd.read_csv(uploaded)
            expected = {"exporter","importer","product","value","year"}
            if not expected.issubset(set(df.columns)):
                st.error(f"CSV debe contener columnas: {expected}. Tu CSV tiene: {set(df.columns)}")
            else:
                df['value'] = pd.to_numeric(df['value'], errors='coerce').fillna(0)
                df = df[df['year'] == int(year)].copy()
                # Calcular TOP 10 por exporter
                top_products = df.groupby(['exporter','product'], as_index=False).agg({'value':'sum'})
                top_products = top_products.sort_values(['exporter','value'], ascending=[True,False])
                top10 = top_products.groupby('exporter').head(10).reset_index(drop=True)
                df_flows = pd.merge(df, top10[['exporter','product']], on=['exporter','product'], how='inner')
                df_flows = df_flows.groupby(['exporter','importer','product'], as_index=False).agg({'value':'sum'})
                df_flows = df_flows.sort_values('value', ascending=False).head(2000)
                st.success("CSV cargado y procesado (TOP 10 por país).")
        except Exception as e:
            st.error("Error leyendo CSV: " + str(e))
    else:
        st.info("No subiste CSV: mostraré datos de ejemplo reducidos para que veas la app en acción.")
        sample = [
            {"exporter":"China","importer":"United States","product":"Electrónica","value":550000000},
            {"exporter":"United States","importer":"China","product":"Aeronaves/Tech","value":130000000},
            {"exporter":"Germany","importer":"France","product":"Machinery","value":90000000},
            {"exporter":"Brazil","importer":"China","product":"Minerales","value":45000000},
            {"exporter":"India","importer":"United Kingdom","product":"Textiles","value":30000000},
            {"exporter":"Japan","importer":"United States","product":"Autos/Parts","value":80000000},
            {"exporter":"United States","importer":"Mexico","product":"Automóviles","value":70000000},
            {"exporter":"Canada","importer":"United States","product":"Petróleo","value":60000000},
            {"exporter":"Australia","importer":"China","product":"Minerals","value":50000000},
        ]
        df_flows = pd.DataFrame(sample)

# ---------------------------
# Preparar coordenadas finales (builtin + uploaded)
# ---------------------------
coords = BUILTIN_COORDS.copy()
if coords_upload:
    coords.update(coords_upload)

# Helper para normalizar nombres comunes
ALT_NAMES = {
    "United States of America":"United States",
    "USA":"United States",
    "U.S.":"United States",
    "UK":"United Kingdom",
    "Korea, Rep.":"South Korea",
    "Russian Federation":"Russia",
    "Viet Nam":"Vietnam"
}

def get_coord(country):
    if pd.isna(country):
        return None, None
    if country in coords:
        return coords[country]['lat'], coords[country]['lon']
    if country in ALT_NAMES and ALT_NAMES[country] in coords:
        c = ALT_NAMES[country]
        return coords[c]['lat'], coords[c]['lon']
    # Intentar nombres parciales
    for key in coords.keys():
        if key.lower() in str(country).lower() or str(country).lower() in key.lower():
            return coords[key]['lat'], coords[key]['lon']
    return None, None

# Añadir lat/lon
if not df_flows.empty:
    df_flows['src_lat'] = df_flows['exporter'].apply(lambda c: get_coord(c)[0])
    df_flows['src_lon'] = df_flows['exporter'].apply(lambda c: get_coord(c)[1])
    df_flows['tgt_lat'] = df_flows['importer'].apply(lambda c: get_coord(c)[0])
    df_flows['tgt_lon'] = df_flows['importer'].apply(lambda c: get_coord(c)[1])
    missing_coords = df_flows[df_flows[['src_lat','src_lon','tgt_lat','tgt_lon']].isna().any(axis=1)]
    if not missing_coords.empty:
        st.warning(f"Algunos flujos no tienen coordenadas en el mapeo incorporado ({len(missing_coords)}). Para cobertura total, sube un CSV con coordenadas (country, lat, lon).")
        st.write(missing_coords[['exporter','importer']].drop_duplicates().head(10))

# ---------------------------
# Construir mapa
# ---------------------------

def build_map(df):
    fig = go.Figure()
    if df.empty:
        fig.update_layout(title="Sin datos para mostrar", geo=dict(projection_type="natural earth"))
        return fig

    max_val = max(df['value'].max(), 1)
    min_w, max_w = 0.8, 8

    for i, row in df.dropna(subset=['src_lat','src_lon','tgt_lat','tgt_lon']).iterrows():
        mid_lat = (row['src_lat'] + row['tgt_lat']) / 2 + 5 * math.sin(i)
        mid_lon = (row['src_lon'] + row['tgt_lon']) / 2
        lats = [row['src_lat'], mid_lat, row['tgt_lat']]
        lons = [row['src_lon'], mid_lon, row['tgt_lon']]
        width = min_w + (row['value'] / max_val) * (max_w - min_w)
        hover = f"{row['exporter']} → {row['importer']}<br>Producto: {row.get('product','N/A')}<br>Valor: ${int(row['value']):,}"
        fig.add_trace(go.Scattergeo(
            lon = lons,
            lat = lats,
            mode = 'lines',
            line = dict(width=width, color='rgba(40,40,120,0.85)'),
            hoverinfo = 'text',
            text = hover,
            showlegend=False
        ))

    all_places = pd.concat([
        df[['exporter','src_lat','src_lon']].rename(columns={'exporter':'country','src_lat':'lat','src_lon':'lon'}),
        df[['importer','tgt_lat','tgt_lon']].rename(columns={'importer':'country','tgt_lat':'lat','tgt_lon':'lon'})
    ])
    all_places = all_places.drop_duplicates(subset=['country']).dropna(subset=['lat','lon'])

    fig.add_trace(go.Scattergeo(
        lon = all_places['lon'],
        lat = all_places['lat'],
        mode = 'markers+text',
        text = all_places['country'],
        textposition="bottom center",
        marker = dict(size=6),
        hoverinfo="text",
        showlegend=False
    ))

    fig.update_layout(
        title=f"Flujos Comerciales — Año {year} — Grupo 3 | NRC: 27028",
        geo = dict(projection_type='natural earth', showland=True, landcolor="rgb(240,240,240)"),
        margin=dict(l=0,r=0,t=40,b=0)
    )
    return fig

fig = build_map(df_flows)
st.plotly_chart(fig, use_container_width=True)

# ---------------------------
# Export HTML
# ---------------------------
buffer = BytesIO()
if st.button("Exportar mapa como HTML (archivo descargable)"):
    try:
        html = fig.to_html(full_html=True)
        buffer.write(html.encode('utf-8'))
        buffer.seek(0)
        st.download_button("Descargar trade_map.html", buffer, file_name=f"trade_map_{year}.html", mime="text/html")
    except Exception as e:
        st.error("Error al exportar HTML: " + str(e))

# ---------------------------
# Final notes
# ---------------------------
st.write("---")
st.markdown("**Notas:**")
st.markdown("- Si la API de UN Comtrade no retorna resultados detallados por producto por límites, sube un CSV con los flujos ya descargados en el formato requerido.")
st.markdown("- Para cobertura completa, sube un CSV con `country,lat,lon`.")
st.markdown("- Si quieres, puedo ampliar el diccionario de coordenadas a ~200 países y preparar un repo listo para desplegar en Streamlit Cloud.")
