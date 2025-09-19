# app.py
import io
import base64
import tempfile
import datetime
import traceback

import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Optional: for PDF export fallback using reportlab or kaleido.
# Kaleido is preferred for Plotly -> images. If not installed, fallback to HTML/Excel exports.
try:
    import plotly.io as pio
    _KAL = True
except Exception:
    _KAL = False

# --- CONFIG PAGE ---
st.set_page_config(page_title="Dashboard Média Unifié • Stratège", page_icon="🧠", layout="wide")


# --- HELPERS & UTILITIES ---
@st.cache_data
def load_and_prepare_data(uploaded_file, platform):
    """Charge, nettoie et prépare les données en fonction de la plateforme. Robuste sur les headers."""
    try:
        header_row = 0
        # For DV360/CM360, detect "Report Fields" header line
        if platform in ["DV360", "CM360"]:
            # read bytes and search for 'Report Fields' if CSV-ish
            try:
                file_content = uploaded_file.read()
                content_str = file_content.decode('utf-8', errors='ignore')
                lines = content_str.splitlines()
                for i, line in enumerate(lines):
                    if "Report Fields" in line:
                        header_row = i + 1
                        break
                uploaded_file.seek(0)
            except Exception:
                # if any decode/read error, keep header_row = 0 and try usual read
                uploaded_file.seek(0)

        if uploaded_file.name.lower().endswith('.csv'):
            df = pd.read_csv(uploaded_file, skiprows=header_row)
        else:
            df = pd.read_excel(uploaded_file, skiprows=header_row)

        # strip column names and normalize whitespace
        df.columns = df.columns.str.strip()
        # optionally lowercase for internal checks (we keep original names for display)
        return df
    except Exception as e:
        st.error(f"Erreur de lecture du fichier : {e}")
        st.error(traceback.format_exc())
        return None


def get_platform_mappings(platform):
    """Mappings par défaut — adapte si besoin."""
    mappings = {
        "Facebook Ads": {
            "date": "Day",
            "campaign": "Campaign name",
            "ad": "Ad name",
            "impressions": "Impressions",
            "clics": "Link clicks",
            "cout": "Amount spent (EUR)"
        },
        "DV360": {
            "campaign": "DV360 Campaign",
            "activity": "Activity",
            "impressions": "Impressions",
            "clics": "Clicks",
            "cout": "DV360 Cost (Account Currency)",
            "conversions": "Total Conversions"
        }
    }
    mappings["CM360"] = mappings["DV360"]
    return mappings.get(platform, {})


def safe_to_numeric(df, col):
    """Retourne une colonne en numeric si existante, sinon None."""
    if col and col in df.columns:
        return pd.to_numeric(df[col], errors='coerce').fillna(0)
    return None


def df_to_excel_bytes(dfs: dict):
    """Créer un excel en mémoire. dfs = {'sheet_name': dataframe}"""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        for name, df in dfs.items():
            df.to_excel(writer, sheet_name=name[:31], index=False)
        # writer.save() est inutile ici car le bloc 'with' s'en charge.
    processed_data = output.getvalue()
    return processed_data


def fig_to_image_bytes(fig, format="png", width=1200, height=600):
    """Convertit une figure plotly en bytes. Essaie kaleido sinon lève Exception."""
    if not _KAL:
        raise RuntimeError("Kaleido non disponible pour exporter les figures.")
    return pio.to_image(fig, format=format, width=width, height=height, scale=2)


def download_link(obj_bytes, filename, mime):
    """Retourne un download link pour un binaire."""
    b64 = base64.b64encode(obj_bytes).decode()
    href = f'<a href="data:{mime};base64,{b64}" download="{filename}">Télécharger {filename}</a>'
    return href


# ------------------------------
# --- DASHBOARD META (enrichi)
# ------------------------------
def display_meta_dashboard(df, mappings):
    """Dashboard Meta enrichi et robuste — s'active uniquement si colonnes présentes."""
    st.sidebar.header("Filtres du Dashboard Meta")

    # Required mappings
    date_col = mappings.get('date')
    campaign_col = mappings.get('campaign')
    ad_col = mappings.get('ad', None)
    imp_col = mappings.get('impressions')
    clics_col = mappings.get('clics')
    cout_col = mappings.get('cout')

    # Quick existence checks
    if date_col not in df.columns:
        st.error(f"Colonne date manquante : attendue '{date_col}'. Pas de dashboard Meta possible.")
        st.dataframe(df.head())
        return

    # Ensure date parsing
    df[date_col] = pd.to_datetime(df[date_col], errors='coerce')

    # MAIN FILTERS
    try:
        min_date = df[date_col].min().date()
        max_date = df[date_col].max().date()
    except Exception:
        st.error("Impossible de déterminer la période dans la colonne date.")
        st.dataframe(df.head())
        return

    start_date, end_date = st.sidebar.date_input(
        "Période",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date
    )

    df_date = df[(df[date_col].dt.date >= start_date) & (df[date_col].dt.date <= end_date)]

    if campaign_col not in df_date.columns:
        st.warning(f"Colonne campagne '{campaign_col}' non trouvée. Certaines vues seront limitées.")
        campaign_list = []
    else:
        campaign_list = df_date[campaign_col].dropna().unique().tolist()

    campaign_type = st.sidebar.radio("Sélecteur rapide de campagnes", ('Toutes', 'Branding', 'Performance'), index=0)

    default_selection = campaign_list
    if campaign_type == 'Branding':
        default_selection = [c for c in campaign_list if 'branding' in str(c).lower()]
    elif campaign_type == 'Performance':
        default_selection = [c for c in campaign_list if 'branding' not in str(c).lower()]

    selected_campaigns = st.sidebar.multiselect("Campagnes spécifiques", options=campaign_list, default=default_selection)
    if selected_campaigns:
        df_filtered = df_date[df_date[campaign_col].isin(selected_campaigns)] if campaign_col in df_date.columns else df_date.copy()
    else:
        df_filtered = df_date.copy()

    st.sidebar.markdown("---")
    st.sidebar.subheader("Objectifs d'Analyse (détectés automatiquement)")
    # detect video columns
    video_cols = [c for c in df.columns if any(k in c.lower() for k in ["video", "view", "thruplay"])]
    video_col = st.sidebar.selectbox("Colonne de vues de vidéo", options=["Ne rien sélectionner"] + video_cols)

    # detect conv cols
    conv_cols = [c for c in df.columns if any(kw in c.lower() for kw in ['lead', 'result', 'visit', 'conversion', 'purchase'])]
    conv_col_1 = st.sidebar.selectbox("Objectif de conversion n°1", options=["Ne rien sélectionner"] + conv_cols)
    conv_col_2 = st.sidebar.selectbox("Objectif de conversion n°2", options=["Ne rien sélectionner"] + conv_cols)

    # Additional optional columns detection
    reach_col_candidates = ['Reach', 'reach', 'Unique users', 'Unique Users']
    reach_col = next((c for c in reach_col_candidates if c in df.columns), None)

    placement_col_candidates = ['Placement', 'placement', 'Publisher Platform', 'publisher platform', 'Platform']
    placement_col = next((c for c in placement_col_candidates if c in df.columns), None)

    creative_image_col_candidates = ['Ad image', 'Ad Preview', 'Ad image URL', 'Ad Creative']
    creative_url_col = next((c for c in creative_image_col_candidates if c in df.columns), None)

    # If filtered dataset is empty handle gracefully
    if df_filtered.empty:
        st.warning("Aucune donnée disponible avec les filtres actuels.")
        st.stop()

    # Ensure numeric columns where present
    for col in [imp_col, clics_col, cout_col, video_col, conv_col_1, conv_col_2, reach_col]:
        if col and col != "Ne rien sélectionner" and col in df_filtered.columns:
            df_filtered[col] = pd.to_numeric(df_filtered[col], errors='coerce').fillna(0)

    # KPIs base
    total_cost = df_filtered[cout_col].sum() if cout_col in df_filtered.columns else 0
    total_impressions = df_filtered[imp_col].sum() if imp_col in df_filtered.columns else 0
    total_clicks = df_filtered[clics_col].sum() if clics_col in df_filtered.columns else 0

    cpm = (total_cost / total_impressions * 1000) if total_impressions > 0 else 0
    ctr = (total_clicks / total_impressions * 100) if total_impressions > 0 else 0
    cpc = (total_cost / total_clicks) if total_clicks > 0 else 0

    total_views = total_conv_1 = total_conv_2 = cpv = view_rate = cpa_1 = cpa_2 = 0
    if video_col != "Ne rien sélectionner" and video_col in df_filtered.columns:
        total_views = df_filtered[video_col].sum()
        cpv = (total_cost / total_views) if total_views > 0 else 0
        view_rate = (total_views / total_impressions * 100) if total_impressions > 0 else 0
    if conv_col_1 != "Ne rien sélectionner" and conv_col_1 in df_filtered.columns:
        total_conv_1 = df_filtered[conv_col_1].sum()
        cpa_1 = (total_cost / total_conv_1) if total_conv_1 > 0 else 0
    if conv_col_2 != "Ne rien sélectionner" and conv_col_2 in df_filtered.columns:
        total_conv_2 = df_filtered[conv_col_2].sum()
        cpa_2 = (total_cost / total_conv_2) if total_conv_2 > 0 else 0

    # Layout - KPIs
    st.title("📊 Dashboard Meta • Vue Synthétique")
    kpi_cols = st.columns(6)
    kpi_cols[0].metric("Dépense Totale", f"{total_cost:,.0f} €")
    kpi_cols[1].metric("Impressions", f"{total_impressions:,.0f}")
    kpi_cols[2].metric("Clics", f"{total_clicks:,.0f}")
    kpi_cols[3].metric("CPM", f"{cpm:.2f} €")
    kpi_cols[4].metric("CTR", f"{ctr:.2f} %")
    kpi_cols[5].metric("CPC", f"{cpc:.2f} €")

    if video_col != "Ne rien sélectionner" and video_col in df_filtered.columns:
        st.markdown(f"**Objectif Vidéo :** {video_col} — Vues : {int(total_views):,} • CPV : {cpv:.3f} € • Taux : {view_rate:.2f}%")

    if conv_col_1 != "Ne rien sélectionner" and conv_col_1 in df_filtered.columns:
        st.markdown(f"**Objectif Conversion 1 :** {conv_col_1} — Total : {int(total_conv_1):,} • CPA : {cpa_1:.2f} €")

    # Tabs
    tab1, tab2, tab3, tab4, tab5 = st.tabs(["Vue d'ensemble", "Campagnes", "Créas", "Placements & Fréquence", "Insights & Export"])

    # -------------------------
    # Tab 1 : Vue d'ensemble
    # -------------------------
    with tab1:
        st.subheader("Performance Globale")
        st.markdown("KPI et évolution quotidienne")
        # daily perf
        daily_cols = {}
        if imp_col in df_filtered.columns:
            daily_cols[imp_col] = 'sum'
        if clics_col in df_filtered.columns:
            daily_cols[clics_col] = 'sum'
        if cout_col in df_filtered.columns:
            daily_cols[cout_col] = 'sum'
        if daily_cols:
            daily_perf = df_filtered.groupby(date_col).agg(daily_cols).reset_index()
            # compute CTR if possible
            if clics_col in daily_perf.columns and imp_col in daily_perf.columns:
                daily_perf['CTR (%)'] = (daily_perf[clics_col] / daily_perf[imp_col] * 100).fillna(0)
            fig = px.line(daily_perf, x=date_col, y=[c for c in daily_perf.columns if c != date_col], title="Évolution journalière")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Pas assez de colonnes numériques pour tracer l'évolution journalière.")

    # -------------------------
    # Tab 2 : Campagnes
    # -------------------------
    with tab2:
        st.subheader("Analyse par Campagne")
        if campaign_col in df_filtered.columns:
            # create enriched data function local but robust
            def create_enriched_data(df_local, group_by_col):
                # set up base aggregation - only if column exists in df
                agg_dict = {}
                if cout_col in df_local.columns: agg_dict[cout_col] = 'sum'
                if imp_col in df_local.columns: agg_dict[imp_col] = 'sum'
                if clics_col in df_local.columns: agg_dict[clics_col] = 'sum'
                for obj in [conv_col_1, conv_col_2, video_col]:
                    if obj and obj != "Ne rien sélectionner" and obj in df_local.columns:
                        agg_dict[obj] = 'sum'

                data = df_local.groupby(group_by_col).agg(agg_dict).reset_index()
                # computed fields
                if (clics_col in data.columns) and (imp_col in data.columns):
                    data['CTR (%)'] = (data[clics_col] / data[imp_col] * 100).fillna(0)
                # CPAs
                if conv_col_1 != "Ne rien sélectionner" and conv_col_1 in data.columns and cout_col in data.columns:
                    data[f'CPA ({conv_col_1})'] = (data[cout_col] / data[conv_col_1]).replace([np.inf, -np.inf], 0).fillna(0)
                if conv_col_2 != "Ne rien sélectionner" and conv_col_2 in data.columns and cout_col in data.columns:
                    data[f'CPA ({conv_col_2})'] = (data[cout_col] / data[conv_col_2]).replace([np.inf, -np.inf], 0).fillna(0)
                if video_col != "Ne rien sélectionner" and video_col in data.columns and cout_col in data.columns:
                    data[f'CPV ({video_col})'] = (data[cout_col] / data[video_col]).replace([np.inf, -np.inf], 0).fillna(0)

                # ensure columns ordering (safely)
                ordered = [group_by_col] + [c for c in [cout_col, imp_col, clics_col, 'CTR (%)'] if c in data.columns]
                # add objectives and computed CPAs/CPVs
                ordered += [c for c in data.columns if c not in ordered]
                return data.reindex(columns=ordered).sort_values(by=cout_col if cout_col in data.columns else ordered[0], ascending=False)

            campaign_data = create_enriched_data(df_filtered, campaign_col)
            st.markdown("### Données agrégées par campagne")
            st.dataframe(campaign_data)

            # Bubble chart: cost vs CPA (if CPA exists)
            if conv_col_1 != "Ne rien sélectionner" and f'CPA ({conv_col_1})' in campaign_data.columns:
                cpa_col_name = f'CPA ({conv_col_1})'
                size_col = conv_col_1 if conv_col_1 in campaign_data.columns else None
                try:
                    fig_bubble = px.scatter(
                        campaign_data,
                        x=cout_col if cout_col in campaign_data.columns else campaign_data.columns[1],
                        y=cpa_col_name,
                        size=size_col if size_col else None,
                        color=campaign_col,
                        hover_name=campaign_col,
                        title="Coût vs CPA (Taille = volume de conversions)"
                    )
                    st.plotly_chart(fig_bubble, use_container_width=True)
                except Exception as e:
                    st.warning("Impossible d'afficher le bubble chart : " + str(e))
            else:
                st.info("La matrice Coût vs CPA nécessite un objectif de conversion 1 présent dans le fichier.")

            # Radar: compare top N campaigns on selected KPIs when available
            radar_kpis = []
            radar_kpis_map = {
                "CPM": lambda d: (d[cout_col] / d[imp_col] * 1000) if cout_col in d.columns and imp_col in d.columns else None,
                "CTR (%)": lambda d: (d['CTR (%)']) if 'CTR (%)' in d.columns else None,
                "CPC": lambda d: (d[cout_col] / d[clics_col]) if cout_col in d.columns and clics_col in d.columns else None,
            }
            # check if we have at least 2 KPIs to plot radar
            available_kpis = [k for k, f in radar_kpis_map.items() if True]  # we'll compute based on columns
            # pick top N campaigns by spend
            top_n = st.number_input("Nombre de campagnes à comparer (radar)", min_value=2, max_value=10, value=3, step=1)
            try:
                top_camps = campaign_data.head(int(top_n))[campaign_col].tolist()
                if len(top_camps) >= 2:
                    # build radar dataframe
                    radar_df = campaign_data[campaign_data[campaign_col].isin(top_camps)].copy()
                    # ensure CTR exists
                    if 'CTR (%)' not in radar_df.columns and (clics_col in radar_df.columns and imp_col in radar_df.columns):
                        radar_df['CTR (%)'] = (radar_df[clics_col] / radar_df[imp_col] * 100).fillna(0)
                    # compute CPM, CPC if possible
                    if cout_col in radar_df.columns and imp_col in radar_df.columns:
                        radar_df['CPM'] = (radar_df[cout_col] / radar_df[imp_col] * 1000).fillna(0)
                    if cout_col in radar_df.columns and clics_col in radar_df.columns:
                        radar_df['CPC'] = (radar_df[cout_col] / radar_df[clics_col]).replace([np.inf, -np.inf], 0).fillna(0)
                    kpi_cols_for_radar = [c for c in ['CPM', 'CTR (%)', 'CPC'] if c in radar_df.columns]
                    if len(kpi_cols_for_radar) >= 2:
                        fig_radar = go.Figure()
                        for _, row in radar_df.iterrows():
                            values = row[kpi_cols_for_radar].values.tolist()
                            # radar requires closed loop
                            fig_radar.add_trace(go.Scatterpolar(
                                r=values + [values[0]],
                                theta=kpi_cols_for_radar + [kpi_cols_for_radar[0]],
                                fill='toself',
                                name=row[campaign_col]
                            ))
                        fig_radar.update_layout(polar=dict(radialaxis=dict(visible=True)))
                        st.plotly_chart(fig_radar, use_container_width=True)
                    else:
                        st.info("Pas assez de KPIs disponibles pour tracer un radar (au moins 2 nécessaires : CPM / CTR / CPC).")
                else:
                    st.info("Sélectionnez au moins 2 campagnes (ou augmentez le top N).")
            except Exception:
                st.info("Impossible de calculer le radar pour le moment.")

        else:
            st.info("Aucune colonne 'Campaign' détectée. Importez un fichier contenant la colonne de campagnes pour utiliser cet onglet.")
            st.dataframe(df_filtered.head())

    # -------------------------
    # Tab 3 : Créas
    # -------------------------
    with tab3:
        st.subheader("Analyse des Créas")
        if ad_col and ad_col in df_filtered.columns:
            ad_data = df_filtered.copy()
            # create basic aggregates
            agg_cols = {}
            if cout_col in ad_data.columns: agg_cols[cout_col] = 'sum'
            if imp_col in ad_data.columns: agg_cols[imp_col] = 'sum'
            if clics_col in ad_data.columns: agg_cols[clics_col] = 'sum'
            if video_col and video_col in ad_data.columns: agg_cols[video_col] = 'sum'
            if conv_col_1 and conv_col_1 in ad_data.columns: agg_cols[conv_col_1] = 'sum'
            ad_agg = ad_data.groupby(ad_col).agg(agg_cols).reset_index()
            if (clics_col in ad_agg.columns) and (imp_col in ad_agg.columns):
                ad_agg['CTR (%)'] = (ad_agg[clics_col] / ad_agg[imp_col] * 100).fillna(0)
            # top & flop by CTR
            if 'CTR (%)' in ad_agg.columns:
                top = ad_agg.nlargest(5, 'CTR (%)')
                flop = ad_agg.nsmallest(5, 'CTR (%)')
                top_flop = pd.concat([top, flop]).sort_values('CTR (%)', ascending=True)
                fig_bar = px.bar(top_flop, x='CTR (%)', y=ad_col, orientation='h', title="Top & Flop Créas par CTR")
                st.plotly_chart(fig_bar, use_container_width=True)
            else:
                st.info("Pas de CTR calculable (manque impressions ou clics).")
            st.markdown("Données détaillées par créa")
            st.dataframe(ad_agg)
            # show creative preview if URL column exists
            if creative_url_col and creative_url_col in df_filtered.columns:
                st.markdown("Aperçu des créas (si URL présente)")
                sample = df_filtered[[ad_col, creative_url_col]].dropna().drop_duplicates().head(10)
                for _, r in sample.iterrows():
                    st.write(r[ad_col])
                    st.image(r[creative_url_col], width=300)
        else:
            st.info("Aucune colonne d'Ad / Créa détectée dans le fichier.")

    # -------------------------
    # Tab 4 : Placements & Fréquence
    # -------------------------
    with tab4:
        st.subheader("Placements & Fréquence")
        # Frequency analysis if reach exists
        if reach_col and reach_col in df_filtered.columns and imp_col in df_filtered.columns:
            st.markdown("### Analyse de la Fréquence")
            df_freq = df_filtered.copy()
            # Frequency = Impressions / Reach (per row), but better to compute aggregated by campaign
            df_freq_grouped = df_freq.groupby(campaign_col).agg({imp_col: 'sum', reach_col: 'sum'}).reset_index()
            df_freq_grouped['Frequency'] = df_freq_grouped[imp_col] / df_freq_grouped[reach_col].replace(0, np.nan)
            avg_freq = df_freq_grouped['Frequency'].mean()
            st.metric("Fréquence Moyenne (campagnes)", f"{avg_freq:.2f}")
            # highlight campaigns with freq > threshold
            threshold = st.number_input("Seuil de fréquence (alerte)", min_value=1.0, max_value=10.0, value=3.0, step=0.1)
            high_freq = df_freq_grouped[df_freq_grouped['Frequency'] > threshold]
            if not high_freq.empty:
                st.warning(f"{len(high_freq)} campagne(s) avec fréquence > {threshold:.1f}")
                st.dataframe(high_freq.sort_values('Frequency', ascending=False))
            # frequency chart
            fig_freq = px.bar(df_freq_grouped.sort_values('Frequency', ascending=False),
                              x='Frequency', y=campaign_col, orientation='h', title="Fréquence par campagne")
            st.plotly_chart(fig_freq, use_container_width=True)
        else:
            st.info("Analyse fréquence désactivée (colonne Reach ou Impressions absente).")

        # Placements analysis
        if placement_col and placement_col in df_filtered.columns:
            st.markdown("### Performance par Placement")
            # aggregate by placement
            agg = {}
            if cout_col in df_filtered.columns: agg[cout_col] = 'sum'
            if imp_col in df_filtered.columns: agg[imp_col] = 'sum'
            if clics_col in df_filtered.columns: agg[clics_col] = 'sum'
            if conv_col_1 and conv_col_1 in df_filtered.columns: agg[conv_col_1] = 'sum'
            if not agg:
                st.info("Pas assez de colonnes pour analyser les placements.")
            else:
                place_df = df_filtered.groupby(placement_col).agg(agg).reset_index()
                if (clics_col in place_df.columns) and (imp_col in place_df.columns):
                    place_df['CTR (%)'] = (place_df[clics_col] / place_df[imp_col] * 100).fillna(0)
                if conv_col_1 and conv_col_1 in place_df.columns and cout_col in place_df.columns:
                    place_df[f'CPA ({conv_col_1})'] = (place_df[cout_col] / place_df[conv_col_1]).replace([np.inf, -np.inf], 0).fillna(0)
                # charts
                st.dataframe(place_df.sort_values(cout_col, ascending=False))
                fig_places = make_subplots(rows=1, cols=2, subplot_titles=("Dépenses par placement", "CTR par placement"))
                try:
                    fig1 = px.treemap(place_df, path=[placement_col], values=cout_col, title="Dépenses par placement")
                    st.plotly_chart(fig1, use_container_width=True)
                except Exception:
                    st.info("Impossible d'afficher le treemap des placements.")
        else:
            st.info("Aucune colonne de placement détectée dans le fichier.")

    # -------------------------
    # Tab 5 : Insights (Anomalies) & Export
    # -------------------------
    with tab5:
        st.subheader("Insights, Détection d'anomalies & Export")
        st.markdown("Analyse d'anomalies simple sur CTR / CPC / CPA (variation sur 7 jours)")

        # prepare daily KPI series if possible
        daily = None
        daily_kpis = {}
        if imp_col in df_filtered.columns: daily_kpis[imp_col] = 'sum'
        if clics_col in df_filtered.columns: daily_kpis[clics_col] = 'sum'
        if cout_col in df_filtered.columns: daily_kpis[cout_col] = 'sum'
        if conv_col_1 != "Ne rien sélectionner" and conv_col_1 in df_filtered.columns:
            daily_kpis[conv_col_1] = 'sum'

        if daily_kpis:
            daily = df_filtered.groupby(date_col).agg(daily_kpis).reset_index()
            if clics_col in daily.columns and imp_col in daily.columns:
                daily['CTR (%)'] = (daily[clics_col] / daily[imp_col] * 100).fillna(0)
            if cout_col in daily.columns and clics_col in daily.columns:
                daily['CPC'] = (daily[cout_col] / daily[clics_col]).replace([np.inf, -np.inf], 0).fillna(0)
            if conv_col_1 != "Ne rien sélectionner" and conv_col_1 in daily.columns and cout_col in daily.columns:
                daily['CPA'] = (daily[cout_col] / daily[conv_col_1]).replace([np.inf, -np.inf], 0).fillna(0)

            # rolling means and detect deviations
            def detect_anomalies(series, window=7, threshold=0.3):
                # threshold relative change (e.g., 0.3 = 30%)
                if series.dropna().shape[0] < window * 2:
                    return []  # not enough data
                roll = series.rolling(window=window, center=True).mean()
                anomalies = []
                for i in range(window, len(series) - window):
                    prev_mean = roll.iloc[max(0, i - window):i].mean()
                    if pd.isna(prev_mean) or prev_mean == 0:
                        continue
                    cur = series.iloc[i]
                    if abs(cur - prev_mean) / prev_mean > threshold:
                        anomalies.append((i, series.index[i], cur, prev_mean))
                return anomalies

            # detect for CTR, CPC, CPA if present
            anomalies_summary = []
            for metric in ['CTR (%)', 'CPC', 'CPA']:
                if metric in daily.columns:
                    anoms = detect_anomalies(daily[metric].reset_index(drop=True), window=7, threshold=0.35)
                    if anoms:
                        anomalies_summary.append((metric, len(anoms)))
            if anomalies_summary:
                for metric, count in anomalies_summary:
                    st.warning(f"Anomalies détectées sur {metric} : {count} point(s) suspect(s).")
            else:
                st.success("Aucune anomalie significative détectée sur CTR/CPC/CPA (test simple).")
            # show daily charts for user
            st.markdown("### Séries journalières")
            for col in ['CTR (%)', 'CPC', 'CPA']:
                if col in daily.columns:
                    fig = px.line(daily, x=date_col, y=col, title=f"{col} dans le temps")
                    st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Pas assez de données pour la détection d'anomalies.")

        st.markdown("---")
        st.markdown("### Export des KPI & Rapports")
        # Prepare exports: Excel summary + HTML report + try PDF if kaleido present
        export_dfs = {"Raw Data (sample)": df_filtered.head(500)}
        # summary KPIs
        summary = {
            "date_range_start": [str(start_date)],
            "date_range_end": [str(end_date)],
            "total_cost": [total_cost],
            "total_impressions": [total_impressions],
            "total_clicks": [total_clicks],
            "CPM": [cpm],
            "CTR (%)": [ctr],
            "CPC": [cpc]
        }
        if video_col != "Ne rien sélectionner" and video_col in df_filtered.columns:
            summary["total_views"] = [total_views]
            summary["CPV"] = [cpv]
        if conv_col_1 != "Ne rien sélectionner" and conv_col_1 in df_filtered.columns:
            summary["total_conv_1"] = [total_conv_1]
            summary["CPA_1"] = [cpa_1]

        summary_df = pd.DataFrame(summary)
        export_dfs["Summary"] = summary_df

        excel_bytes = df_to_excel_bytes(export_dfs)
        st.markdown(download_link(excel_bytes, f"report_summary_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), unsafe_allow_html=True)

        # Try export PDF using Kaleido if available: collect some figs into images
        pdf_btn = st.button("🖨️ Générer un rapport PDF (si kaleido installé)")
        if pdf_btn:
            buffer_files = {}
            figs_to_export = []
            # try to build a selection of key figures
            try:
                # daily CTR figure
                if daily is not None and 'CTR (%)' in daily.columns:
                    figs_to_export.append(px.line(daily, x=date_col, y='CTR (%)', title='CTR (%) quotidien'))
                if 'campaign_col' in locals() and campaign_col in df_filtered.columns:
                    # top campaign spend treemap
                    try:
                        camp_sum = df_filtered.groupby(campaign_col).agg({cout_col: 'sum'}).reset_index()
                        figs_to_export.append(px.treemap(camp_sum, path=[campaign_col], values=cout_col, title='Budget par campagne'))
                    except Exception:
                        pass
                # add KPI table as fig
                try:
                    kpi_table = summary_df.T.reset_index()
                    kpi_table.columns = ['metric', 'value']
                    table_fig = go.Figure(data=[go.Table(
                        header=dict(values=list(kpi_table.columns)),
                        cells=dict(values=[kpi_table['metric'], kpi_table['value']])
                    )])
                    figs_to_export.append(table_fig)
                except Exception:
                    pass

                if _KAL and len(figs_to_export) > 0:
                    images = []
                    for i, fig in enumerate(figs_to_export):
                        img_bytes = fig_to_image_bytes(fig, format="png")
                        images.append(img_bytes)
                        buffer_files[f"fig_{i}.png"] = img_bytes
                    # create a simple PDF by embedding PNGs using PIL/ReportLab if available or using external tools.
                    try:
                        # Try with PIL + img2pdf approach (if installed)
                        try:
                            from PIL import Image
                            import img2pdf
                            pil_images = []
                            for i, img_b in enumerate(images):
                                tmp = io.BytesIO(img_b)
                                pil_img = Image.open(tmp).convert("RGB")
                                pil_images.append(pil_img)
                            pdf_bytes = img2pdf.convert([io.BytesIO(img.tobytes()) for img in pil_images])
                            # Note: this approach is fragile; prefer kaleido + reportlab in prod.
                            st.success("PDF généré (méthode pil/ img2pdf) — au cas où, un fallback HTML/Excel est disponible.")
                            st.download_button("Télécharger le PDF", data=pdf_bytes, file_name=f"report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf", mime="application/pdf")
                        except Exception:
                            # fallback: zip images in html
                            html_parts = ["<html><body><h1>Rapport</h1>"]
                            for i, img_b in enumerate(images):
                                b64 = base64.b64encode(img_b).decode()
                                html_parts.append(f"<h2>Figure {i+1}</h2><img src='data:image/png;base64,{b64}' style='max-width:100%;height:auto' />")
                            html_parts.append("</body></html>")
                            html_bytes = "\n".join(html_parts).encode('utf-8')
                            st.warning("Impossible de créer un PDF automatiquement (pas de dépendance PDF complète). Fourniture d'un rapport HTML en remplacement.")
                            st.download_button("Télécharger le rapport HTML", data=html_bytes, file_name=f"report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.html", mime="text/html")
                    except Exception:
                        st.error("Erreur lors de la génération du PDF : " + traceback.format_exc())
                        # fallback to excel (already provided)
                else:
                    st.info("Kaleido non disponible ou aucune figure à exporter — téléchargement Excel/HTML fourni.")
                    # Provide HTML report fallback
                    html_parts = ["<html><body><h1>Rapport (fallback)</h1>"]
                    html_parts.append("<h2>Summary</h2>")
                    html_parts.append(summary_df.to_html(index=False))
                    html_parts.append("</body></html>")
                    st.download_button("Télécharger le rapport HTML", data="\n".join(html_parts).encode('utf-8'), file_name=f"report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.html", mime="text/html")
            except Exception as e:
                st.error("Erreur lors de la préparation du rapport : " + str(e))
                st.error(traceback.format_exc())

        st.markdown("### Export rapide des données filtrées")
        csv_btn = st.download_button("Télécharger CSV (données filtrées)", data=df_filtered.to_csv(index=False).encode('utf-8'), file_name=f"filtered_data_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv", mime="text/csv")
        # Excel button already provided above via link

    # End tabs

# ------------------------------
# Programmatic Dashboard (DV360 / CM360)
# ------------------------------
def display_programmatic_dashboard(df, mappings):
    """Conserve ta logique programmatique, avec robustesse."""
    st.sidebar.header("Filtres du Dashboard Programmatique")
    activity_col = mappings.get('activity')
    conv_col = mappings.get('conversions')
    imp_col = mappings.get('impressions')
    clics_col = mappings.get('clics')
    cout_col = mappings.get('cout')

    selected_activity = None
    if activity_col and activity_col in df.columns:
        activities = df[activity_col].dropna().unique().tolist()
        if activities:
            selected_activity = st.sidebar.selectbox("Analyser le pixel (Activity)", options=activities)
            if selected_activity:
                df = df[df[activity_col] == selected_activity]

    # numeric casting
    for col in [imp_col, clics_col, cout_col, conv_col]:
        if col and col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

    total_cost = df[cout_col].sum() if cout_col in df.columns else 0
    total_imp = df[imp_col].sum() if imp_col in df.columns else 0
    total_clics = df[clics_col].sum() if clics_col in df.columns else 0
    total_conv = df[conv_col].sum() if conv_col and conv_col in df.columns else 0

    cpm = (total_cost / total_imp * 1000) if total_imp > 0 else 0
    ctr = (total_clics / total_imp * 100) if total_imp > 0 else 0
    cpc = (total_cost / total_clics) if total_clics > 0 else 0
    cpa = (total_cost / total_conv) if total_conv > 0 else 0

    st.header(f"Dashboard Programmatique • {selected_activity or 'Vue Globale'}")
    kpi_cols = st.columns(5)
    kpi_cols[0].metric("Dépense", f"{total_cost:,.0f} €")
    kpi_cols[1].metric("Impressions", f"{total_imp:,.0f}")
    kpi_cols[2].metric("Clics", f"{total_clics:,.0f}")
    kpi_cols[3].metric("Conversions", f"{total_conv:,.0f}")
    kpi_cols[4].metric("CPA", f"{cpa:.2f} €")

    st.markdown("---")
    st.subheader("Analyse des Activités / Pixels")
    if conv_col and conv_col in df.columns and activity_col in df.columns:
        df_grouped = df.groupby(activity_col).agg({
            cout_col: 'sum' if cout_col in df.columns else ('sum' if cout_col else None),
            imp_col: 'sum' if imp_col in df.columns else None,
            clics_col: 'sum' if clics_col in df.columns else None,
            conv_col: 'sum'
        }).reset_index()
        if cout_col and conv_col in df_grouped.columns:
            df_grouped['CPA'] = (df_grouped[cout_col] / df_grouped[conv_col]).replace([np.inf, -np.inf], 0).fillna(0)
        if imp_col in df_grouped.columns and clics_col in df_grouped.columns:
            df_grouped['CTR (%)'] = (df_grouped[clics_col] / df_grouped[imp_col] * 100).fillna(0)
        st.dataframe(df_grouped)
        try:
            fig = px.bar(df_grouped, x=activity_col, y='CPA', color='CTR (%)', title="Performance par Activity (Pixel)")
            st.plotly_chart(fig, use_container_width=True)
        except Exception:
            st.info("Impossible d'afficher le graphique des activities.")
    else:
        st.info("Aucune colonne de conversion ou d'activity détectée.")

# ------------------------------
# Main
# ------------------------------
def main():
    st.sidebar.image("https://storage.googleapis.com/agent-ux-mediabucket-prod/agent_assets%2Fdata-analytics-logo.png", width=150)
    st.sidebar.header("Configuration de la Source")
    source = st.sidebar.selectbox("1. Sélectionnez la plateforme", ("Facebook Ads", "DV360", "CM360", "Autre"))
    uploaded_file = st.sidebar.file_uploader("2. Chargez votre rapport", type=["csv", "xlsx", "xls"])

    if uploaded_file:
        df_original = load_and_prepare_data(uploaded_file, source)
        if df_original is not None:
            mappings = get_platform_mappings(source)
            if source == "Facebook Ads":
                display_meta_dashboard(df_original, mappings)
            elif source in ["DV360", "CM360"]:
                display_programmatic_dashboard(df_original, mappings)
            else:
                st.info("Plateforme non supportée pour un dashboard avancé.")
                st.dataframe(df_original.head())
        else:
            st.error("Impossible de charger le fichier. Vérifiez le format / encodage.")
    else:
        st.write("👋 Bienvenue ! Sélectionnez une plateforme et chargez un fichier pour commencer.")
        st.write("Astuce : si ton export contient des colonnes 'Reach', 'Placement' ou des conversions nommées ('lead', 'visit', etc.), des modules additionnels s'activeront automatiquement.")

if __name__ == "__main__":
    main()