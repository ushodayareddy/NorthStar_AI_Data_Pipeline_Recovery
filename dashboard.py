import streamlit as st
import pandas as pd
import plotly.express as px
import json

from pathlib import Path
from recovery_simulator import (
    recover,
    calculate_fingerprint,
    ACTIONS
)

# ------------------------------------
# PAGE CONFIGURATION
# ------------------------------------

st.set_page_config(
    page_title="NorthStar Reliability",
    page_icon="🛡️",
    layout="wide"
)

OUTPUT = Path("outputs")
INPUT = Path("input")

st.markdown("""
<style>

.stApp {
    background-color: #F3F6FA;
    color: #142740;
}

section[data-testid="stSidebar"] {
    background-color: #10243E;
}

section[data-testid="stSidebar"] * {
    color: #FFFFFF;
}

div[data-testid="stMetric"] {
    background-color: #FFFFFF;
    border: 1px solid #DCE5EF;
    border-radius: 14px;
    padding: 20px;
    border-left: 5px solid #008C83;
}

div[data-testid="stMetric"] * {
    color: #142740;
}

h1, h2, h3 {
    color: #10243E;
}

</style>
""", unsafe_allow_html=True)


# ------------------------------------
# LOAD DATA
# ------------------------------------

def load_json(path):

    with open(path, encoding="utf-8") as file:
        return json.load(file)


def load_audit():

    path = OUTPUT / "mission_f" / "audit.jsonl"

    if path.exists():
        return pd.read_json(path, lines=True)

    return pd.DataFrame()


runs = pd.read_csv(
    OUTPUT / "pipeline_observability.csv"
)

diagnoses = load_json(
    OUTPUT / "ai_diagnosis.json"
)

plans = load_json(
    OUTPUT / "recovery_plans.json"
)

audit = load_audit()

orders = pd.read_csv(
    INPUT / "orders_batch.csv"
)

payments = pd.read_csv(
    INPUT / "payments_batch.csv"
)

batch_id = "B26-" + calculate_fingerprint()[:12]


# ------------------------------------
# PAYMENT RECONCILIATION
# ------------------------------------

orders["expected_amount"] = (
    orders["quantity"] * orders["unit_price"]
    - orders["discount"]
)

successful = payments[
    payments["payment_status"].str.lower() == "success"
]

payment_summary = successful.groupby(
    "order_id"
).agg(
    received_amount=("amount", "sum"),
    payment_count=("payment_id", "count")
).reset_index()

reconciliation = orders[
    ["order_id", "expected_amount"]
].merge(
    payment_summary,
    on="order_id",
    how="outer"
).fillna(0)

reconciliation["variance"] = (
    reconciliation["expected_amount"]
    - reconciliation["received_amount"]
)

variance = reconciliation["variance"].sum()

missing_payments = int(
    (reconciliation["payment_count"] == 0).sum()
)

duplicate_payments = int(
    (reconciliation["payment_count"] > 1).sum()
)


# ------------------------------------
# INCIDENT SUMMARY
# ------------------------------------

severity_map = {
    "INC-01": "Critical",
    "INC-02": "High",
    "INC-03": "High",
    "INC-04": "Critical",
    "INC-05": "Medium",
    "INC-06": "High"
}

priority = {
    "Critical": 1,
    "High": 2,
    "Medium": 3,
    "Low": 4
}


def recovery_status(incident):

    if incident not in ACTIONS:
        return "Manual Review"

    registry = (
        OUTPUT / "mission_f"
        / batch_id
        / ACTIONS[incident]
        / "registry.json"
    )

    if registry.exists():
        return load_json(registry)["status"]

    return "Pending"


incident_rows = []

for item in diagnoses:

    incident_id = item["incident_id"]

    incident_rows.append({
        "Incident": incident_id,
        "Summary": item["summary"],
        "Severity": severity_map.get(
            incident_id, "Low"
        ),
        "Confidence": item["confidence"],
        "Recovery": recovery_status(incident_id)
    })

incidents = pd.DataFrame(incident_rows)

incidents["Priority"] = incidents[
    "Severity"
].map(priority)

incidents = incidents.sort_values("Priority")

resolved = int(
    (incidents["Recovery"] == "RESOLVED").sum()
)


# ------------------------------------
# SIDEBAR
# ------------------------------------

st.sidebar.title("🛡️ NORTHSTAR")

st.sidebar.caption(
    "DATA RELIABILITY PLATFORM"
)

st.sidebar.divider()

page = st.sidebar.radio(
    "Navigation",
    [
        "Executive Overview",
        "Pipeline Monitoring",
        "Incident Console",
        "Root Cause Analysis",
        "Business Impact",
        "Recovery Planner",
        "Recovery Simulator",
        "Audit History"
    ]
)

st.sidebar.divider()

st.sidebar.write("Day 06 Hackathon")
st.sidebar.write("Environment: Local")
st.sidebar.write("AI: Offline fallback")
st.sidebar.write("Approval: Required")


# ------------------------------------
# EXECUTIVE OVERVIEW
# ------------------------------------

if page == "Executive Overview":

    st.title("NorthStar Reliability Dashboard")

    st.caption(
        "Autonomous Data Pipeline Recovery "
        "and Reliability Platform"
    )

    st.divider()

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Pipeline Runs", len(runs))
    c2.metric("Detected Incidents", len(incidents))
    c3.metric("Recovered in Staging", resolved)
    c4.metric(
        "Pending Review",
        len(incidents) - resolved
    )

    st.write("")

    c5, c6, c7, c8 = st.columns(4)

    c5.metric(
        "Failed Runs",
        int((runs["status"] == "FAILED").sum())
    )

    c6.metric(
        "Warning Runs",
        int((runs["status"] == "WARNING").sum())
    )

    c7.metric(
        "Payment Variance",
        f"₹{variance:,.2f}"
    )

    c8.metric("Audit Events", len(audit))

    st.divider()

    left, right = st.columns(2)

    with left:

        status_data = runs[
            "status"
        ].value_counts().reset_index()

        status_data.columns = ["Status", "Count"]

        fig = px.pie(
            status_data,
            names="Status",
            values="Count",
            hole=0.65,
            title="Original Pipeline Status",
            color="Status",
            color_discrete_map={
                "FAILED": "#DC3545",
                "WARNING": "#F4A62A",
                "SUCCESS": "#008C83"
            }
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

    with right:

        fig = px.bar(
            runs,
            x="run_id",
            y=["source_count", "loaded_count"],
            barmode="group",
            title="Source vs Loaded Records",
            color_discrete_sequence=[
                "#163E68",
                "#00A693"
            ]
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

    st.subheader("Incident Overview")

    st.dataframe(
        incidents.drop(columns="Priority"),
        hide_index=True,
        use_container_width=True
    )


# ------------------------------------
# PIPELINE MONITORING
# ------------------------------------

elif page == "Pipeline Monitoring":

    st.title("Pipeline Monitoring")

    st.subheader("Execution Metrics")

    st.dataframe(
        runs[[
            "run_id",
            "status",
            "duration_minutes",
            "source_count",
            "loaded_count",
            "rejected_count",
            "count_difference",
            "health"
        ]],
        hide_index=True,
        use_container_width=True
    )

    fig = px.bar(
        runs,
        x="run_id",
        y="count_difference",
        color="status",
        title="Pipeline Loading Discrepancies",
        color_discrete_map={
            "FAILED": "#DC3545",
            "WARNING": "#F4A62A",
            "SUCCESS": "#008C83"
        }
    )

    st.plotly_chart(
        fig,
        use_container_width=True
    )

    st.subheader("Consolidated Run Evidence")

    st.dataframe(
        runs,
        hide_index=True,
        use_container_width=True
    )

    st.download_button(
        "Download Monitoring Report",
        runs.to_csv(index=False),
        "pipeline_observability.csv",
        "text/csv"
    )


# ------------------------------------
# INCIDENT CONSOLE
# ------------------------------------

elif page == "Incident Console":

    st.title("Incident Operations Console")

    severity = st.selectbox(
        "Filter by severity",
        ["All", "Critical", "High", "Medium", "Low"]
    )

    filtered = incidents.copy()

    if severity != "All":

        filtered = filtered[
            filtered["Severity"] == severity
        ]

    for _, row in filtered.iterrows():

        with st.container(border=True):

            heading = (
                f"{row['Incident']} — "
                f"{row['Summary']}"
            )

            if row["Severity"] == "Critical":
                st.error(heading)

            elif row["Severity"] == "High":
                st.warning(heading)

            else:
                st.info(heading)

            st.write("Severity:", row["Severity"])
            st.write("Recovery:", row["Recovery"])

            diagnosis = next(
                d for d in diagnoses
                if d["incident_id"] == row["Incident"]
            )

            with st.expander("View Evidence"):

                for evidence in diagnosis["evidence_refs"]:
                    st.write("•", evidence)

    st.caption(
        "Severity uses predefined incident categories "
        "pending reliability engine integration."
    )


# ------------------------------------
# ROOT CAUSE ANALYSIS
# ------------------------------------

elif page == "Root Cause Analysis":

    st.title("AI Root-Cause Assistant")

    st.info(
        "Offline fallback mode — "
        "evidence-based rule explanations"
    )

    selected = st.selectbox(
        "Select Incident",
        [d["incident_id"] for d in diagnoses]
    )

    diagnosis = next(
        d for d in diagnoses
        if d["incident_id"] == selected
    )

    st.subheader(diagnosis["summary"])

    st.write(
        "**Likely Cause:**",
        diagnosis["likely_cause"]
    )

    st.write(
        "**Confidence:**",
        diagnosis["confidence"]
    )

    st.subheader("Supporting Evidence")

    for evidence in diagnosis["evidence_refs"]:
        st.write("•", evidence)

    st.subheader("Recommended Actions")

    for action in diagnosis["recommended_actions"]:
        st.success(action)

    st.subheader("Potential Risks")

    for risk in diagnosis["risks"]:
        st.warning(risk)

    st.subheader("Next Diagnostic Checks")

    for check in diagnosis["next_checks"]:
        st.write("•", check)

    st.download_button(
        "Download Diagnosis",
        json.dumps(diagnosis, indent=4),
        f"{selected}_diagnosis.json",
        "application/json"
    )


# ------------------------------------
# BUSINESS IMPACT
# ------------------------------------

elif page == "Business Impact":

    st.title("Business Impact Assessment")

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "Missing Payments",
        missing_payments
    )

    c2.metric(
        "Repeated Payment References",
        duplicate_payments
    )

    c3.metric(
        "Payment Variance",
        f"₹{variance:,.2f}"
    )

    st.divider()

    c4, c5 = st.columns(2)

    c4.metric(
        "Expected Revenue",
        f"₹{reconciliation['expected_amount'].sum():,.2f}"
    )

    c5.metric(
        "Received Payments",
        f"₹{reconciliation['received_amount'].sum():,.2f}"
    )

    issues = reconciliation[
        (reconciliation["variance"] != 0)
        | (reconciliation["payment_count"] != 1)
    ]

    st.subheader("Payment Discrepancies")

    st.dataframe(
        issues,
        hide_index=True,
        use_container_width=True
    )

    st.download_button(
        "Download Reconciliation Report",
        reconciliation.to_csv(index=False),
        "payment_reconciliation.csv",
        "text/csv"
    )


# ------------------------------------
# RECOVERY PLANNER
# ------------------------------------

elif page == "Recovery Planner":

    st.title("Recovery Recommendation Planner")

    selected = st.selectbox(
        "Select Incident",
        [p["incident_id"] for p in plans]
    )

    plan = next(
        p for p in plans
        if p["incident_id"] == selected
    )

    st.subheader(plan["recovery_purpose"])

    st.write(
        "Current recovery status:",
        recovery_status(selected)
    )

    for step in plan["steps"]:

        with st.expander(
            f"Step {step['step']} — {step['action']}",
            expanded=True
        ):

            st.write("Purpose:", step["purpose"])

            st.write(
                "Precondition:",
                step["precondition"]
            )

            st.write(
                "Expected Result:",
                step["expected_result"]
            )

            st.write("Risk:", step["risk"])

            st.write("Rollback:", step["rollback"])

            if step["approval_required"]:
                st.warning("Human approval required")
            else:
                st.info("Read-only operation")


# ------------------------------------
# RECOVERY SIMULATOR
# ------------------------------------

elif page == "Recovery Simulator":

    st.title("Controlled Recovery Simulator")

    st.warning(
        "All recovery operations are restricted "
        "to local staging datasets."
    )

    selected = st.selectbox(
        "Select Recovery Incident",
        list(ACTIONS.keys())
    )

    selected_plan = next(
        p for p in plans
        if p["incident_id"] == selected
    )

    step = selected_plan["steps"][1]

    st.write("Action:", step["action"])
    st.write("Risk:", step["risk"])
    st.write("Rollback:", step["rollback"])

    if step["approval_required"] is not True:
        st.error("Invalid approval configuration")
        st.stop()

    with st.form("approval_form", clear_on_submit=True):

        approver = st.text_input("Approver Name")

        approval = st.checkbox(
            "I approve this local recovery simulation",
            key=f"approve_{selected}"
        )

        submitted = st.form_submit_button(
            "Submit Recovery Decision"
        )

    if submitted:

        if not approver.strip():
            st.error("Enter the approver name.")

        else:

            try:

                result = recover(
                    selected,
                    approver,
                    approval
                )

                if result["status"] == "RESOLVED":
                    st.success(result["status"])

                else:
                    st.info(result["status"])

                st.json(result)

            except Exception as error:
                st.error(str(error))

    st.divider()

    st.subheader("Before and After Verification")

    comparison = []

    for incident, action in ACTIONS.items():

        registry = (
            OUTPUT / "mission_f"
            / batch_id
            / action
            / "registry.json"
        )

        if registry.exists():

            record = load_json(registry)

            comparison.append({
                "Incident": incident,
                "Before": record["before"]["rows"],
                "After": record["after"]["rows"],
                "Missing After": record["after"]["missing"],
                "Duplicates After": record["after"]["duplicates"],
                "Status": record["status"]
            })

    if comparison:

        comparison_df = pd.DataFrame(comparison)

        st.dataframe(
            comparison_df,
            hide_index=True,
            use_container_width=True
        )

        fig = px.bar(
            comparison_df,
            x="Incident",
            y=["Before", "After"],
            barmode="group",
            title="Recovery Effectiveness",
            color_discrete_sequence=[
                "#F4A62A",
                "#008C83"
            ]
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )


# ------------------------------------
# AUDIT HISTORY
# ------------------------------------

elif page == "Audit History":

    st.title("Approval and Audit History")

    if audit.empty:

        st.info("No recovery events recorded.")

    else:

        c1, c2, c3 = st.columns(3)

        c1.metric(
            "Blocked",
            int((audit["status"] == "BLOCKED").sum())
        )

        c2.metric(
            "Resolved",
            int((audit["status"] == "RESOLVED").sum())
        )

        c3.metric(
            "Skipped",
            int(
                audit["status"].str.startswith(
                    "SKIPPED"
                ).sum()
            )
        )

        st.subheader("Execution History")

        st.dataframe(
            audit[[
                "timestamp",
                "incident",
                "action",
                "approver",
                "status",
                "batch"
            ]],
            hide_index=True,
            use_container_width=True
        )

        st.download_button(
            "Download Audit Report",
            audit.to_csv(index=False),
            "audit_report.csv",
            "text/csv"
        )