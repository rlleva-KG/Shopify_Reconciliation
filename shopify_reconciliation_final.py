import pandas as pd
import streamlit as st

RECOGNIZED_STATUS = "fulfilled"
PAID_STATUS = "paid"

def parse_orders(uploaded_file):
    df = pd.read_csv(uploaded_file)
    df["Paid at"] = pd.to_datetime(df["Paid at"], errors="coerce")
    df["Fulfilled at"] = pd.to_datetime(df["Fulfilled at"], errors="coerce")
    df["Paid Month"] = df["Paid at"].dt.to_period("M")
    df["Fulfilled Month"] = df["Fulfilled at"].dt.to_period("M")

    for col in ["Lineitem quantity", "Lineitem price", "Discount Amount", "Shipping", "Taxes"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    df["Gross Revenue"] = df["Lineitem quantity"] * df["Lineitem price"]
    return df

def recognized_revenue(df):
    fulfilled = df[df["Fulfillment Status"].str.lower() == RECOGNIZED_STATUS].copy()
    fulfilled["Recognized Discounts"] = fulfilled["Discount Amount"]
    fulfilled["Recognized Shipping"] = fulfilled["Shipping"]
    fulfilled["Recognized Taxes"] = fulfilled["Taxes"]
    fulfilled["Net Recognized Revenue"] = (
        fulfilled["Gross Revenue"] + fulfilled["Recognized Shipping"] - fulfilled["Recognized Discounts"]
    )
    return fulfilled.groupby("Fulfilled Month").agg({
        "Gross Revenue": "sum",
        "Recognized Discounts": "sum",
        "Recognized Shipping": "sum",
        "Recognized Taxes": "sum",
        "Net Recognized Revenue": "sum"
    }).reset_index().rename(columns={"Fulfilled Month": "Month"})

def deferred_revenue(df):
    deferred = df[
        (df["Financial Status"].str.lower() == PAID_STATUS) &
        ((df["Fulfilled at"].isna()) | (df["Paid Month"] != df["Fulfilled Month"]))
    ].copy()
    deferred["Deferred Discount"] = deferred["Discount Amount"]
    deferred["Deferred Shipping"] = deferred["Shipping"]
    deferred["Deferred Taxes"] = deferred["Taxes"]
    deferred["Net Deferred Revenue"] = (
        deferred["Gross Revenue"] + deferred["Deferred Shipping"] - deferred["Deferred Discount"]
    )
    return deferred

def merchant_cashflow(uploaded_file):
    df = pd.read_csv(uploaded_file)
    df["Transaction Date"] = pd.to_datetime(df["Transaction Date"], errors="coerce")
    df["Month"] = df["Transaction Date"].dt.to_period("M")
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce")
    df["Fee"] = pd.to_numeric(df["Fee"], errors="coerce")
    df["Net"] = pd.to_numeric(df["Net"], errors="coerce")
    charges = df[df["Type"].str.lower() == "charge"]
    return charges.groupby("Month").agg({
        "Amount": "sum",
        "Fee": "sum",
        "Net": "sum"
    }).reset_index().rename(columns={
        "Amount": "Gross Cash from Customers",
        "Fee": "Merchant Fees",
        "Net": "Net Cash Received"
    })

def summarize(orders_file, transactions_file):
    orders_df = parse_orders(orders_file)
    recognized_df = recognized_revenue(orders_df)
    deferred_df = deferred_revenue(orders_df)
    deferred_summary = deferred_df.groupby("Paid Month").agg({
        "Gross Revenue": "sum",
        "Deferred Discount": "sum",
        "Deferred Shipping": "sum",
        "Deferred Taxes": "sum",
        "Net Deferred Revenue": "sum"
    }).reset_index().rename(columns={"Paid Month": "Month"})
    merchant_flow = merchant_cashflow(transactions_file)
    revenue_summary = pd.merge(recognized_df, merchant_flow, on="Month", how="outer")
    return revenue_summary.fillna(0), deferred_summary.fillna(0), deferred_df

def generate_merged_deferred_report(deferred_summary, deferred_df):
    deferrals = deferred_df.groupby("Paid Month")["Net Deferred Revenue"].sum().rename("Deferred In").reset_index()
    recognitions = deferred_df.groupby("Fulfilled Month")["Net Deferred Revenue"].sum().rename("Deferred Out").reset_index()
    rollforward = pd.merge(deferrals, recognitions, left_on="Paid Month", right_on="Fulfilled Month", how="outer")
    rollforward["Month"] = rollforward["Paid Month"].combine_first(rollforward["Fulfilled Month"])
    rollforward = rollforward.groupby("Month").agg({
        "Deferred In": "sum",
        "Deferred Out": "sum"
    }).sort_index().fillna(0).reset_index()
    rollforward["Opening Balance"] = rollforward["Deferred In"].cumsum().shift(1).fillna(0) - rollforward["Deferred Out"].cumsum().shift(1).fillna(0)
    rollforward["Closing Balance"] = rollforward["Opening Balance"] + rollforward["Deferred In"] - rollforward["Deferred Out"]
    final = pd.merge(deferred_summary, rollforward, on="Month", how="outer").fillna(0)
    return final

# === Streamlit Web App ===
st.set_page_config(page_title="Shopify Revenue Reconciliation Tool")
st.title("📊 Shopify Revenue Reconciliation Tool")

orders_file = st.file_uploader("Upload Shopify Orders CSV", type=["csv"], key="orders")
transactions_file = st.file_uploader("Upload Shopify Payment Transactions CSV", type=["csv"], key="transactions")

if orders_file and transactions_file:
    revenue_summary, deferred_summary, deferred_df = summarize(orders_file, transactions_file)
    combined_deferred = generate_merged_deferred_report(deferred_summary, deferred_df)

    tab1, tab2 = st.tabs(["📈 Recognized Revenue", "📦 Deferred Revenue (Merged)"])

    with tab1:
        st.subheader("Recognized Revenue and Cashflow")
        st.dataframe(revenue_summary)
        csv1 = revenue_summary.to_csv(index=False).encode("utf-8")
        st.download_button("Download Revenue Summary", csv1, "revenue_summary.csv", "text/csv")

    with tab2:
        st.subheader("Deferred Revenue Summary with Rollforward")
        st.dataframe(combined_deferred)
        csv2 = combined_deferred.to_csv(index=False).encode("utf-8")
        st.download_button("Download Deferred Revenue Report", csv2, "deferred_combined_summary.csv", "text/csv")

else:
    st.info("Please upload both the Orders and Payment Transactions CSV files.")
