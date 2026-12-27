
from pathlib import Path

import pandas as pd
import streamlit as st
import plotly.express as px


# ============================================================
# STOCKPILOT AI - BUSINESS INTELLIGENCE DASHBOARD
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

FORECAST_FILE = (
    ROOT / "data/processed/demand_forecasts_v1/"
    "28_day_demand_forecasts.parquet"
)

INVENTORY_FILE = (
    ROOT / "data/processed/inventory_recommendations_v1/"
    "inventory_recommendations.parquet"
)


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="StockPilot AI | Retail Intelligence",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ============================================================
# CUSTOM STYLING
# ============================================================

st.markdown("""
<style>
    .main {
        background-color: #f7f9fc;
    }

    .block-container {
        padding-top: 1.5rem;
    }

    .metric-card {
        background-color: white;
        padding: 18px;
        border-radius: 12px;
        border: 1px solid #e5e7eb;
    }

    .dashboard-note {
        background-color: #fff8e6;
        padding: 12px 16px;
        border-radius: 8px;
        border-left: 4px solid #e6a23c;
        color: #624b16;
    }
</style>
""", unsafe_allow_html=True)


# ============================================================
# LOAD DATA
# ============================================================

@st.cache_data
def load_data():
    if not FORECAST_FILE.exists():
        raise FileNotFoundError(
            f"Forecast file not found: {FORECAST_FILE}"
        )

    if not INVENTORY_FILE.exists():
        raise FileNotFoundError(
            f"Inventory file not found: {INVENTORY_FILE}"
        )

    forecasts = pd.read_parquet(FORECAST_FILE)
    inventory = pd.read_parquet(INVENTORY_FILE)

    forecasts["forecast_date"] = pd.to_datetime(
        forecasts["forecast_date"]
    )

    return forecasts, inventory


try:
    forecasts, inventory = load_data()
except Exception as error:
    st.error(f"Unable to load project data: {error}")
    st.stop()


# ============================================================
# HEADER
# ============================================================

st.title("📦 StockPilot AI")
st.subheader("Intelligent Inventory & Retail Operations Agent")

st.caption(
    "Demand Forecasting | Inventory Intelligence | "
    "Replenishment Recommendations | Retail Analytics"
)

st.divider()


# ============================================================
# SIDEBAR
# ============================================================

st.sidebar.title("StockPilot AI")

st.sidebar.markdown("### Dashboard Navigation")

page = st.sidebar.radio(
    "Select Module",
    [
        "Executive Overview",
        "Demand Forecasting",
        "Inventory Intelligence",
        "Product Analytics",
        "Model Performance"
    ]
)

st.sidebar.divider()

st.sidebar.markdown("### Project Information")

st.sidebar.write("**Dataset:** M5 Walmart Retail")
st.sidebar.write("**Forecast Model:** LightGBM")
st.sidebar.write("**Forecast Horizon:** 28 Days")
st.sidebar.write("**Products:** 3,049")
st.sidebar.write("**Stores:** 10")

st.sidebar.divider()

st.sidebar.caption(
    "StockPilot AI | Academic Portfolio Project"
)


# ============================================================
# COMMON METRICS
# ============================================================

total_products = inventory["item_id"].nunique()
total_stores = inventory["store_id"].nunique()
total_pairs = len(inventory)

total_forecast_demand = forecasts[
    "predicted_units"
].sum()

total_reorder_units = inventory[
    "suggested_reorder_quantity"
].sum()

reorder_count = (
    inventory["inventory_status"] == "REORDER NOW"
).sum()

monitor_count = (
    inventory["inventory_status"] == "MONITOR"
).sum()

healthy_count = (
    inventory["inventory_status"] == "HEALTHY"
).sum()

total_forecast_revenue = forecasts[
    "predicted_units"
].mul(
    forecasts["sell_price"]
).sum()


# ============================================================
# EXECUTIVE OVERVIEW
# ============================================================

if page == "Executive Overview":

    st.header("Executive Overview")

    st.markdown(
        "A consolidated view of forecasted demand and "
        "inventory replenishment recommendations."
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Products",
        f"{total_products:,}"
    )

    col2.metric(
        "Stores",
        f"{total_stores:,}"
    )

    col3.metric(
        "Forecast Demand",
        f"{total_forecast_demand:,.0f} units"
    )

    col4.metric(
        "Suggested Reorder",
        f"{total_reorder_units:,.0f} units"
    )

    st.divider()

    st.subheader("Inventory Status")

    c1, c2, c3 = st.columns(3)

    c1.metric("Reorder Now", f"{reorder_count:,}")
    c2.metric("Monitor", f"{monitor_count:,}")
    c3.metric("Healthy", f"{healthy_count:,}")

    status_data = pd.DataFrame({
        "Inventory Status": [
            "REORDER NOW",
            "MONITOR",
            "HEALTHY"
        ],
        "Product-Store Pairs": [
            reorder_count,
            monitor_count,
            healthy_count
        ]
    })

    fig_status = px.pie(
        status_data,
        names="Inventory Status",
        values="Product-Store Pairs",
        title="Inventory Recommendation Distribution",
        hole=0.48
    )

    st.plotly_chart(
        fig_status,
        use_container_width=True
    )

    st.divider()

    st.subheader("28-Day Demand Forecast")

    daily_forecast = (
        forecasts.groupby("forecast_date", as_index=False)
        ["predicted_units"].sum()
    )

    fig_daily = px.line(
        daily_forecast,
        x="forecast_date",
        y="predicted_units",
        markers=True,
        title="Total Forecasted Daily Demand"
    )

    fig_daily.update_layout(
        xaxis_title="Forecast Date",
        yaxis_title="Predicted Units"
    )

    st.plotly_chart(
        fig_daily,
        use_container_width=True
    )

    st.markdown("""
    <div class="dashboard-note">
    <b>Data limitation:</b> Inventory quantities and supplier
    lead times are simulated demonstration inputs. The M5
    dataset does not provide actual on-hand inventory.
    </div>
    """, unsafe_allow_html=True)


# ============================================================
# DEMAND FORECASTING
# ============================================================

elif page == "Demand Forecasting":

    st.header("Demand Forecasting")

    st.write(
        "Explore the 28-day LightGBM demand forecast "
        "for individual products and stores."
    )

    selected_store = st.selectbox(
        "Select Store",
        sorted(forecasts["store_id"].unique())
    )

    store_data = forecasts[
        forecasts["store_id"] == selected_store
    ]

    selected_item = st.selectbox(
        "Select Product",
        sorted(store_data["item_id"].unique())
    )

    product_data = store_data[
        store_data["item_id"] == selected_item
    ].sort_values("forecast_date")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "28-Day Predicted Demand",
        f"{product_data['predicted_units'].sum():,.1f}"
    )

    col2.metric(
        "Average Daily Demand",
        f"{product_data['predicted_units'].mean():,.2f}"
    )

    col3.metric(
        "Forecast Revenue",
        f"{(product_data['predicted_units'] * product_data['sell_price']).sum():,.2f}"
    )

    fig_product = px.line(
        product_data,
        x="forecast_date",
        y="predicted_units",
        markers=True,
        title=f"28-Day Forecast: {selected_item} | {selected_store}"
    )

    fig_product.update_layout(
        xaxis_title="Date",
        yaxis_title="Predicted Units"
    )

    st.plotly_chart(
        fig_product,
        use_container_width=True
    )

    st.subheader("Forecast Records")

    st.dataframe(
        product_data,
        use_container_width=True,
        hide_index=True
    )

    csv = product_data.to_csv(index=False).encode("utf-8")

    st.download_button(
        "Download Product Forecast CSV",
        data=csv,
        file_name=f"{selected_item}_{selected_store}_forecast.csv",
        mime="text/csv"
    )


# ============================================================
# INVENTORY INTELLIGENCE
# ============================================================

elif page == "Inventory Intelligence":

    st.header("Inventory Intelligence")

    st.write(
        "Explore reorder recommendations, safety stock, "
        "simulated inventory and product priorities."
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Product-Store Pairs", f"{total_pairs:,}")
    col2.metric("Reorder Now", f"{reorder_count:,}")
    col3.metric("Monitor", f"{monitor_count:,}")
    col4.metric("Suggested Units", f"{total_reorder_units:,}")

    st.divider()

    st.subheader("Filter Recommendations")

    filter_col1, filter_col2, filter_col3 = st.columns(3)

    with filter_col1:
        store_options = ["All"] + sorted(
            inventory["store_id"].unique().tolist()
        )

        selected_store = st.selectbox(
            "Store",
            store_options
        )

    with filter_col2:
        status_options = [
            "All",
            "REORDER NOW",
            "MONITOR",
            "HEALTHY"
        ]

        selected_status = st.selectbox(
            "Inventory Status",
            status_options
        )

    with filter_col3:
        selected_abc = st.selectbox(
            "ABC Category",
            ["All", "A", "B", "C"]
        )

    filtered = inventory.copy()

    if selected_store != "All":
        filtered = filtered[
            filtered["store_id"] == selected_store
        ]

    if selected_status != "All":
        filtered = filtered[
            filtered["inventory_status"] == selected_status
        ]

    if selected_abc != "All":
        filtered = filtered[
            filtered["abc_category"] == selected_abc
        ]

    st.write(
        f"Showing **{len(filtered):,}** product-store records"
    )

    display_columns = [
        "item_id",
        "store_id",
        "forecast_28_day_demand",
        "average_daily_demand",
        "safety_stock",
        "reorder_point",
        "simulated_on_hand_inventory",
        "suggested_reorder_quantity",
        "inventory_status",
        "reorder_priority",
        "abc_category"
    ]

    st.dataframe(
        filtered[display_columns],
        use_container_width=True,
        hide_index=True
    )

    csv = filtered.to_csv(index=False).encode("utf-8")

    st.download_button(
        "Download Inventory Recommendations",
        data=csv,
        file_name="stockpilot_inventory_recommendations.csv",
        mime="text/csv"
    )

    st.divider()

    st.subheader("Highest Reorder Quantities")

    top_reorders = filtered.nlargest(
        15,
        "suggested_reorder_quantity"
    )

    fig_reorders = px.bar(
        top_reorders,
        x="item_id",
        y="suggested_reorder_quantity",
        color="inventory_status",
        title="Top 15 Suggested Reorder Quantities",
        hover_data=["store_id", "abc_category"]
    )

    st.plotly_chart(
        fig_reorders,
        use_container_width=True
    )

    st.markdown("""
    <div class="dashboard-note">
    <b>Important:</b> Current inventory, stock coverage and
    lead time are simulated. Reorder recommendations are
    illustrative, not live purchasing instructions.
    </div>
    """, unsafe_allow_html=True)


# ============================================================
# PRODUCT ANALYTICS
# ============================================================

elif page == "Product Analytics":

    st.header("Product Analytics")

    st.write(
        "Understand forecast demand, revenue contribution "
        "and ABC product-store classifications."
    )

    abc_summary = (
        inventory.groupby("abc_category", as_index=False)
        .agg(
            product_store_pairs=("item_id", "count"),
            forecast_revenue=("forecast_revenue", "sum"),
            forecast_demand=("forecast_28_day_demand", "sum")
        )
    )

    fig_abc = px.bar(
        abc_summary,
        x="abc_category",
        y="forecast_revenue",
        color="abc_category",
        title="Forecast Revenue by ABC Category"
    )

    st.plotly_chart(
        fig_abc,
        use_container_width=True
    )

    st.subheader("Top 20 Products by Forecast Demand")

    top_products = (
        inventory.groupby("item_id", as_index=False)
        .agg(
            forecast_demand=("forecast_28_day_demand", "sum"),
            forecast_revenue=("forecast_revenue", "sum")
        )
        .nlargest(20, "forecast_demand")
    )

    fig_products = px.bar(
        top_products,
        x="item_id",
        y="forecast_demand",
        title="Top 20 Products by Forecast Demand"
    )

    st.plotly_chart(
        fig_products,
        use_container_width=True
    )

    st.dataframe(
        top_products,
        use_container_width=True,
        hide_index=True
    )


# ============================================================
# MODEL PERFORMANCE
# ============================================================

elif page == "Model Performance":

    st.header("Demand Forecast Model Performance")

    st.write(
        "LightGBM was evaluated against a seasonal naive "
        "baseline using the held-out test period."
    )

    st.info(
        "Test period: 2015-10-01 to 2016-04-24. "
        "These are historical M5 dataset dates, not live forecasts."
    )

    comparison = pd.DataFrame({
        "Metric": ["MAE", "RMSE", "WAPE", "MAPE"],
        "Seasonal Naive": [
            1.2104,
            2.9263,
            92.7166,
            85.9736
        ],
        "LightGBM": [
            0.9482,
            2.0179,
            72.6344,
            56.5628
        ]
    })

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "LightGBM MAE",
        "0.9482"
    )

    col2.metric(
        "LightGBM WAPE",
        "72.63%"
    )

    col3.metric(
        "WAPE Improvement",
        "21.66%"
    )

    st.subheader("Model Comparison")

    st.dataframe(
        comparison,
        use_container_width=True,
        hide_index=True
    )

    comparison_long = comparison.melt(
        id_vars="Metric",
        var_name="Model",
        value_name="Score"
    )

    fig_comparison = px.bar(
        comparison_long,
        x="Metric",
        y="Score",
        color="Model",
        barmode="group",
        title="LightGBM vs Seasonal Naive Baseline"
    )

    st.plotly_chart(
        fig_comparison,
        use_container_width=True
    )

    st.markdown("""
    **Interpretation**

    - LightGBM achieved lower MAE and RMSE.
    - WAPE improved by approximately 21.66% relative to
      the seasonal naive baseline.
    - WAPE remains relatively high at 72.63%, so forecast
      accuracy still has room for improvement.
    - Results are based on the historical M5 test period.
    """)


# ============================================================
# FOOTER
# ============================================================

st.divider()

st.caption(
    "StockPilot AI | LightGBM Demand Forecasting | "
    "Inventory Intelligence | M5 Walmart Retail Dataset"
)
