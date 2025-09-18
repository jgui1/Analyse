# On importe les bibliothèques nécessaires
import streamlit as st
import pandas as pd

# --- Configuration de la page ---
st.set_page_config(
    page_title="Analyseur de Campagne Média",
    page_icon="📊",
    layout="wide"
)

# --- Titre de l'application ---
st.title("📊 Analyseur de Rapport de Campagne Média")
st.write("Uploadez votre rapport pour calculer automatiquement les KPIs et visualiser les résultats.")

# --- Barre latérale pour les inputs ---
with st.sidebar:
    st.header("Configuration")
    
    # 1. Demander la provenance du rapport
    source = st.selectbox(
        "Quelle est la provenance du rapport ?",
        ("Google Ads", "Facebook Ads", "LinkedIn Ads", "Twitter Ads", "Autre")
    )

    # 2. Uploader le fichier
    uploaded_file = st.file_uploader(
        "Chargez votre rapport ici (CSV ou Excel)",
        type=["csv", "xlsx"]
    )

# --- Zone principale pour l'analyse ---
if uploaded_file is not None:
    # Lire le fichier avec Pandas
    try:
        if uploaded_file.name.endswith('.csv'):
            df = pd.read_csv(uploaded_file)
        else:
            df = pd.read_excel(uploaded_file)
    except Exception as e:
        st.error(f"Erreur lors de la lecture du fichier : {e}")
        st.stop() # Arrête l'exécution si le fichier ne peut être lu

    st.header("Aperçu des données brutes")
    st.write("Voici les 5 premières lignes de votre fichier.")
    st.dataframe(df.head())

    st.header("Mappage des colonnes")
    st.info("Veuillez indiquer à l'application quelles colonnes correspondent aux métriques standards.", icon="ℹ️")

    # Créer des colonnes pour une mise en page plus propre
    col1, col2, col3 = st.columns(3)

    # Obtenir la liste des colonnes du fichier uploadé
    columns = df.columns.tolist()

    with col1:
        impressions_col = st.selectbox("Colonne des Impressions", options=columns)
        clics_col = st.selectbox("Colonne des Clics", options=columns)
    with col2:
        cout_col = st.selectbox("Colonne du Coût", options=columns)
        conversion_col = st.selectbox("Colonne des Conversions (Visites)", options=columns)
    with col3:
        # Optionnel: une colonne pour regrouper les données (ex: par campagne)
        dimension_col = st.selectbox("Colonne de regroupement (ex: Campagne)", options=columns)


    # Bouton pour lancer l'analyse
    if st.button("Lancer l'analyse", type="primary"):
        st.header("Résultats de l'analyse")

        # --- Calculs des KPIs ---
        # On s'assure que les colonnes sont numériques pour les calculs
        for col in [impressions_col, clics_col, cout_col, conversion_col]:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

        # Calculer les métriques, en évitant les divisions par zéro
        df['CTR (%)'] = (df[clics_col] / df[impressions_col] * 100).fillna(0)
        df['CPC'] = (df[cout_col] / df[clics_col]).fillna(0)
        df['CPM'] = (df[cout_col] / df[impressions_col] * 1000).fillna(0)
        df['Coût par Visite'] = (df[cout_col] / df[conversion_col]).fillna(0)
        
        # --- Affichage des KPIs globaux ---
        st.subheader("Indicateurs de Performance Clés (KPIs) Globaux")
        
        total_cost = df[cout_col].sum()
        total_impressions = df[impressions_col].sum()
        total_clics = df[clics_col].sum()
        total_conversions = df[conversion_col].sum()

        # Calculer les moyennes pondérées
        avg_cpm = (total_cost / total_impressions * 1000) if total_impressions > 0 else 0
        avg_cpc = (total_cost / total_clics) if total_clics > 0 else 0
        avg_ctr = (total_clics / total_impressions * 100) if total_impressions > 0 else 0
        avg_cost_per_visit = (total_cost / total_conversions) if total_conversions > 0 else 0

        kpi1, kpi2, kpi3, kpi4 = st.columns(4)
        kpi1.metric(label="CPM Moyen", value=f"{avg_cpm:.2f} €")
        kpi2.metric(label="CPC Moyen", value=f"{avg_cpc:.2f} €")
        kpi3.metric(label="CTR Moyen", value=f"{avg_ctr:.2f} %")
        kpi4.metric(label="Coût par Visite Moyen", value=f"{avg_cost_per_visit:.2f} €")

        # --- Affichage des visualisations ---
        st.subheader("Data Visualisation")
        
        # Graphique à barres du coût par dimension (ex: par campagne)
        st.write(f"**Coût par {dimension_col}**")
        cost_by_dim = df.groupby(dimension_col)[cout_col].sum().sort_values(ascending=False)
        st.bar_chart(cost_by_dim)

        # Graphique du CTR par dimension
        st.write(f"**CTR (%) par {dimension_col}**")
        ctr_by_dim = df.groupby(dimension_col)['CTR (%)'].mean().sort_values(ascending=False)
        st.bar_chart(ctr_by_dim)

        # --- Affichage du tableau de données enrichi ---
        st.subheader("Données analysées")
        st.write("Voici votre tableau de données avec les nouvelles colonnes calculées.")
        # On arrondit les nouvelles colonnes pour une meilleure lisibilité
        df_display = df.copy()
        for col in ['CTR (%)', 'CPC', 'CPM', 'Coût par Visite']:
            df_display[col] = df_display[col].round(2)
        st.dataframe(df_display)

else:
    st.info("Veuillez charger un fichier pour commencer l'analyse.")