import streamlit as st
import pandas as pd
import plotly.express as px
import json

from pathlib import Path
from reliability import analyze

from recovery_simulator import (
    recover,
    calculate_fingerprint,
    ACTIONS
)


# ==========================================================
# PAGE CONFIGURATION
# ==========================================================

st.set_page_config(
    page_title="NorthStar Reliability",
    page_icon="🛡️",
    layout="wide"
)


# ==========================================================
# DASHBOARD STYLING
# ==========================================================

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
    min-height: 120px;
}

div[data-testid="stMetric"] * {
    color: #142740;
}

h1, h2, h3 {
    color: #10243E;
}

div[data-testid="stDataFrame"] {
    border-radius: 10px;
}

</style>
""", unsafe_allow_html=True)


# ==========================================================
# FILE LOCATIONS
# ==========================================================

INPUT = Path("input")
OUTPUT = Path("outputs")
RECOVERY = OUTPUT / "mission_f"


# ==========================================================
# DATA LOADING FUNCTIONS
# ==========================================================

def load_json(path):

    with open(path, encoding="utf-8") as file:
        return json.load(file)


def load_audit():

    path = RECOVERY / "audit.jsonl"

    if path.exists() and path.stat().st_size > 0:

        return pd.read_json(
            path,
            lines=True
        )

    return pd.DataFrame()


# ==========================================================
# LOAD EXISTING MODULE OUTPUTS
# ==========================================================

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

batch_id = "B26-" + calculate_fingerprint()[:12]


# ==========================================================
# INTEGRATED RELIABILITY ENGINE
# ==========================================================

reliability_result = analyze(
    input_dir=str(INPUT)
)

engine_incidents = reliability_result["incidents"]

evidence_tables = reliability_result[
    "evidence_tables"
]

investigation_count = reliability_result[
    "needs_investigation_count"
]

engine_lookup = {
    item["incident_id"]: item
    for item in engine_incidents
}

diagnosis_lookup = {
    item["incident_id"]: item
    for item in diagnoses
}

plan_lookup = {
    item["incident_id"]: item
    for item in plans
}


# ==========================================================
# RECOVERY STATUS
# ==========================================================

def recovery_status(incident):

    if incident not in ACTIONS:
        return "Manual Review"

    registry = (
        RECOVERY
        / batch_id
        / ACTIONS[incident]
        / "registry.json"
    )

    if registry.exists():

        record = load_json(registry)

        return record.get(
            "status",
            "Pending"
        )

    return "Pending"


# ==========================================================
# DYNAMIC INCIDENT SUMMARY
# ==========================================================

incident_rows = []

for item in engine_incidents:

    incident_id = item["incident_id"]

    if not item["triggered"]:
        continue

    diagnosis = diagnosis_lookup.get(
        incident_id, {}
    )

    exposure = item.get(
        "financial_impact_magnitude"
    )

    incident_rows.append({

        "Priority": item["rank"],

        "Incident": incident_id,

        "Summary": item["title"],

        "Severity": item["severity"],

        "Affected Records": item.get(
            "affected_records"
        ),

        "Confidence": diagnosis.get(
            "confidence",
            "Needs investigation"
        ),

        "Recovery": recovery_status(
            incident_id
        ),

        "Exposure (INR)": (
            float(exposure)
            if exposure is not None
            else None
        )
    })


incidents = pd.DataFrame(
    incident_rows,
    columns=[
        "Priority",
        "Incident",
        "Summary",
        "Severity",
        "Affected Records",
        "Confidence",
        "Recovery",
        "Exposure (INR)"
    ]
)

incidents = incidents.sort_values(
    "Priority"
)

resolved = int(
    (incidents["Recovery"] == "RESOLVED").sum()
)


# ==========================================================
# PAYMENT RECONCILIATION
# ==========================================================

reconciliation = pd.DataFrame(
    evidence_tables.get(
        "payment_reconciliation", []
    )
)

payment_available = (
    not reconciliation.empty
    and {
        "expected",
        "received",
        "variance",
        "successful_payment_count"
    }.issubset(reconciliation.columns)
)

if payment_available:

    numeric_columns = [
        "expected",
        "received",
        "variance",
        "successful_payment_count"
    ]

    for column in numeric_columns:

        reconciliation[column] = pd.to_numeric(
            reconciliation[column],
            errors="coerce"
        )

    expected_revenue = reconciliation[
        "expected"
    ].sum()

    received_revenue = reconciliation[
        "received"
    ].sum()

    variance = reconciliation[
        "variance"
    ].sum()

    missing_payments = int((
        (reconciliation["successful_payment_count"] == 0)
        & (reconciliation["expected"] > 0)
    ).sum())

    duplicate_payments = int((
        reconciliation["successful_payment_count"] > 1
    ).sum())

    issues = reconciliation[
        (reconciliation["variance"] != 0)
        | (
            reconciliation[
                "successful_payment_count"
            ] != 1
        )
    ].copy()

else:

    expected_revenue = None
    received_revenue = None
    variance = None
    missing_payments = None
    duplicate_payments = None

    issues = pd.DataFrame()


def money(value):

    if value is None or pd.isna(value):
        return "N/A"

    return f"₹{float(value):,.2f}"


gross_exposure = engine_lookup.get(
    "INC-03", {}
).get("financial_impact_magnitude")


# ==========================================================
# SIDEBAR NAVIGATION
# ==========================================================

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

st.sidebar.write("Engine: Integrated")

st.sidebar.divider()

st.sidebar.caption(
    "NorthStar Retail Analytics"
)


if investigation_count:

    st.warning(
        f"{investigation_count} incident rules "
        "require further investigation."
    )


# ==========================================================
# PAGE 1 - EXECUTIVE OVERVIEW
# ==========================================================

if page == "Executive Overview":

    st.title(
        "NorthStar Reliability Dashboard"
    )

    st.caption(
        "AI-Powered Autonomous Data Pipeline "
        "Recovery and Reliability Platform"
    )

    st.divider()

    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "Pipeline Runs",
        len(runs)
    )

    c2.metric(
        "Detected Incidents",
        len(incidents)
    )

    c3.metric(
        "Recovered in Staging",
        resolved
    )

    c4.metric(
        "Pending Review",
        len(incidents) - resolved
    )

    st.write("")

    c5, c6, c7, c8 = st.columns(4)

    c5.metric(
        "Failed Runs",
        int(
            (runs["status"] == "FAILED").sum()
        )
    )

    c6.metric(
        "Warning Runs",
        int(
            (runs["status"] == "WARNING").sum()
        )
    )

    c7.metric(
        "Payment Variance",
        money(variance)
    )

    c8.metric(
        "Audit Events",
        len(audit)
    )

    st.divider()

    left, right = st.columns(2)

    with left:

        status_data = (
            runs["status"]
            .value_counts()
            .reset_index()
        )

        status_data.columns = [
            "Status",
            "Count"
        ]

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

        fig.update_layout(
            paper_bgcolor="white"
        )

        st.plotly_chart(
            fig,
            width="stretch"
        )

    with right:

        fig = px.bar(
            runs,
            x="run_id",
            y=[
                "source_count",
                "loaded_count"
            ],
            barmode="group",
            title="Source vs Loaded Records",
            color_discrete_sequence=[
                "#163E68",
                "#00A693"
            ],
            labels={
                "run_id": "Run ID",
                "value": "Record Count",
                "variable": "Record Type"
            }
        )

        fig.update_xaxes(dtick=1)

        st.plotly_chart(
            fig,
            width="stretch"
        )

    st.subheader(
        "Ranked Incident Overview"
    )

    st.caption(
        reliability_result["ranking"]
    )

    st.dataframe(
        incidents,
        hide_index=True,
        width="stretch"
    )

    st.download_button(
        "Download Incident Summary",
        incidents.to_csv(index=False),
        "incident_summary.csv",
        "text/csv"
    )


# ==========================================================
# PAGE 2 - PIPELINE MONITORING
# ==========================================================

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
            "failed_checks",
            "health"
        ]],
        hide_index=True,
        width="stretch"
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
        },
        labels={
            "run_id": "Run ID",
            "count_difference": "Record Difference"
        }
    )

    fig.update_xaxes(dtick=1)

    st.plotly_chart(
        fig,
        width="stretch"
    )

    st.subheader(
        "Consolidated Run Evidence"
    )

    st.dataframe(
        runs,
        hide_index=True,
        width="stretch"
    )

    st.download_button(
        "Download Monitoring Report",
        runs.to_csv(index=False),
        "pipeline_observability.csv",
        "text/csv"
    )


# ==========================================================
# PAGE 3 - INCIDENT CONSOLE
# ==========================================================

elif page == "Incident Console":

    st.title(
        "Incident Operations Console"
    )

    st.success(
        "Integrated deterministic reliability engine"
    )

    st.caption(
        reliability_result["ranking"]
    )

    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "Critical",
        int(
            (incidents["Severity"] == "Critical").sum()
        )
    )

    c2.metric(
        "High",
        int(
            (incidents["Severity"] == "High").sum()
        )
    )

    c3.metric(
        "Medium",
        int(
            (incidents["Severity"] == "Medium").sum()
        )
    )

    c4.metric(
        "Needs Investigation",
        investigation_count
    )

    st.divider()

    severity = st.selectbox(
        "Filter by severity",
        [
            "All",
            "Critical",
            "High",
            "Medium",
            "Low"
        ]
    )

    filtered = incidents.copy()

    if severity != "All":

        filtered = filtered[
            filtered["Severity"] == severity
        ]

    if filtered.empty:

        st.info(
            "No matching triggered incidents."
        )

    for _, row in filtered.iterrows():

        incident_id = row["Incident"]

        detail = engine_lookup[incident_id]

        with st.container(border=True):

            heading = (
                f"Priority {row['Priority']} | "
                f"{incident_id} — "
                f"{row['Summary']}"
            )

            if row["Severity"] == "Critical":

                st.error(heading)

            elif row["Severity"] == "High":

                st.warning(heading)

            else:

                st.info(heading)

            a, b, c = st.columns(3)

            a.metric(
                "Affected Records",
                row["Affected Records"]
            )

            b.metric(
                "Financial Exposure",
                money(row["Exposure (INR)"])
            )

            c.metric(
                "Staging Recovery",
                row["Recovery"]
            )

            st.write(
                "**Run ID:**",
                detail["run_id"]
            )

            st.write(
                "**Severity:**",
                row["Severity"]
            )

            st.write(
                "**Original Incident Status:**",
                detail["status"]
            )

            with st.expander(
                "View Calculated Evidence"
            ):

                st.write(detail["evidence"])

                st.write(
                    "**Recommended Disposition**"
                )

                st.write(
                    detail["recommended_disposition"]
                )

                diagnosis = diagnosis_lookup.get(
                    incident_id, {}
                )

                st.write(
                    "**Supporting Pipeline Logs**"
                )

                for evidence in diagnosis.get(
                    "evidence_refs", []
                ):

                    st.write("•", evidence)

    for detail in engine_incidents:

        if detail["status"] == "NEEDS_INVESTIGATION":

            st.warning(
                f"{detail['incident_id']} — "
                f"{detail['evidence']}"
            )

    st.download_button(
        "Download Ranked Incident Report",
        incidents.to_csv(index=False),
        "ranked_incidents.csv",
        "text/csv"
    )


# ==========================================================
# PAGE 4 - ROOT CAUSE ANALYSIS
# ==========================================================

elif page == "Root Cause Analysis":

    st.title("AI Root-Cause Assistant")

    st.info(
        "Offline fallback mode — "
        "evidence-based rule explanations"
    )

    selected = st.selectbox(
        "Select Incident",
        list(diagnosis_lookup.keys())
    )

    diagnosis = diagnosis_lookup[selected]

    engine_detail = engine_lookup.get(
        selected, {}
    )

    st.subheader(
        diagnosis["summary"]
    )

    a, b, c = st.columns(3)

    a.metric(
        "Confidence",
        diagnosis["confidence"]
    )

    b.metric(
        "Severity",
        engine_detail.get(
            "severity",
            "Unknown"
        )
    )

    c.metric(
        "Affected Records",
        engine_detail.get(
            "affected_records"
        )
    )

    st.divider()

    st.subheader("Likely Root Cause")

    st.write(
        diagnosis["likely_cause"]
    )

    st.subheader(
        "Calculated Reliability Evidence"
    )

    st.write(
        engine_detail.get(
            "evidence",
            "Needs investigation"
        )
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


# ==========================================================
# PAGE 5 - BUSINESS IMPACT
# ==========================================================

elif page == "Business Impact":

    st.title("Business Impact Assessment")

    st.subheader(
        "Incident-wise Business Exposure"
    )

    st.info(
        "These incidents represent independent "
        "scenarios. Financial exposures must "
        "not be added together."
    )

    impact = incidents[[
        "Priority",
        "Incident",
        "Summary",
        "Severity",
        "Affected Records",
        "Exposure (INR)"
    ]].copy()

    st.dataframe(
        impact,
        hide_index=True,
        width="stretch"
    )

    financial = impact.dropna(
        subset=["Exposure (INR)"]
    )

    if not financial.empty:

        fig = px.bar(
            financial,
            x="Incident",
            y="Exposure (INR)",
            color="Severity",
            text="Exposure (INR)",
            title="Financial Exposure by Incident",
            color_discrete_map={
                "Critical": "#DC3545",
                "High": "#F4A62A",
                "Medium": "#008C83",
                "Low": "#163E68"
            }
        )

        fig.update_traces(
            texttemplate="₹%{text:,.2f}",
            textposition="outside",
            cliponaxis=False
        )

        st.plotly_chart(
            fig,
            width="stretch"
        )

    st.download_button(
        "Download Business Impact Report",
        impact.to_csv(index=False),
        "business_impact.csv",
        "text/csv"
    )

    st.divider()

    # SCHEMA DRIFT

    st.subheader("Schema Drift Detection")

    schema_data = pd.DataFrame(
        evidence_tables.get(
            "schema_differences", []
        )
    )

    st.write(
        engine_lookup.get(
            "INC-04", {}
        ).get(
            "evidence",
            "Needs investigation"
        )
    )

    st.dataframe(
        schema_data,
        hide_index=True,
        width="stretch"
    )

    st.divider()

    # QUALITY ASSESSMENT

    st.subheader("Data Quality Assessment")

    quality_data = pd.DataFrame(
        evidence_tables.get(
            "quality_failed_rows", []
        )
    )

    quality_incident = engine_lookup.get(
        "INC-06", {}
    )

    st.write(
        quality_incident.get(
            "evidence",
            "Needs investigation"
        )
    )

    if quality_incident.get("triggered"):

        st.warning(
            "Quality threshold breached. "
            "Batch publication requires review."
        )

    with st.expander(
        "View Invalid Records"
    ):

        st.dataframe(
            quality_data,
            hide_index=True,
            width="stretch"
        )

    # ADDITIONAL INCIDENT EVIDENCE

    with st.expander("Missing Orders"):

        st.dataframe(
            pd.DataFrame(
                evidence_tables.get(
                    "missing_orders", []
                )
            ),
            hide_index=True,
            width="stretch"
        )

    with st.expander("Duplicate Orders"):

        st.dataframe(
            pd.DataFrame(
                evidence_tables.get(
                    "duplicate_orders", []
                )
            ),
            hide_index=True,
            width="stretch"
        )

    with st.expander("Late-arriving Records"):

        st.dataframe(
            pd.DataFrame(
                evidence_tables.get(
                    "late_records", []
                )
            ),
            hide_index=True,
            width="stretch"
        )

    st.divider()

    # PAYMENT RECONCILIATION

    st.subheader("Payment Reconciliation")

    if payment_available:

        gross_col, net_col = st.columns(2)

        gross_col.metric(
            "Gross Payment Discrepancy",
            money(gross_exposure)
        )

        net_col.metric(
            "Net Payment Variance",
            money(variance)
        )

        st.write("")

        c1, c2 = st.columns(2)

        c1.metric(
            "Missing Payments",
            missing_payments
        )

        c2.metric(
            "Orders With Multiple Payments",
            duplicate_payments
        )

        st.write("")

        c3, c4 = st.columns(2)

        c3.metric(
            "Expected Revenue",
            money(expected_revenue)
        )

        c4.metric(
            "Received Payments",
            money(received_revenue)
        )

        st.subheader(
            "Payment Discrepancies"
        )

        st.dataframe(
            issues,
            hide_index=True,
            width="stretch"
        )

        st.download_button(
            "Download Reconciliation Report",
            reconciliation.to_csv(index=False),
            "payment_reconciliation.csv",
            "text/csv"
        )

    else:

        st.warning(
            "Payment evidence unavailable. "
            "Needs investigation."
        )


# ==========================================================
# PAGE 6 - RECOVERY PLANNER
# ==========================================================

elif page == "Recovery Planner":

    st.title(
        "Recovery Recommendation Planner"
    )

    selected = st.selectbox(
        "Select Incident",
        list(plan_lookup.keys())
    )

    plan = plan_lookup[selected]

    st.subheader(
        plan["recovery_purpose"]
    )

    st.write(
        "Current recovery status:",
        recovery_status(selected)
    )

    detail = engine_lookup.get(
        selected, {}
    )

    st.info(
        detail.get(
            "recommended_disposition",
            "Needs investigation"
        )
    )

    for step in plan["steps"]:

        with st.expander(
            f"Step {step['step']} — "
            f"{step['action']}",
            expanded=True
        ):

            st.write(
                "Purpose:",
                step["purpose"]
            )

            st.write(
                "Precondition:",
                step["precondition"]
            )

            st.write(
                "Expected Result:",
                step["expected_result"]
            )

            st.write(
                "Risk:",
                step["risk"]
            )

            st.write(
                "Rollback:",
                step["rollback"]
            )

            if step["approval_required"]:

                st.warning(
                    "Human approval required"
                )

            else:

                st.info(
                    "Read-only operation"
                )

    st.download_button(
        "Download Recovery Plan",
        json.dumps(plan, indent=4),
        f"{selected}_recovery_plan.json",
        "application/json"
    )


# ==========================================================
# PAGE 7 - RECOVERY SIMULATOR
# ==========================================================

elif page == "Recovery Simulator":

    st.title(
        "Controlled Recovery Simulator"
    )

    st.warning(
        "All recovery operations are restricted "
        "to local staging datasets."
    )

    selected = st.selectbox(
        "Select Recovery Incident",
        list(ACTIONS.keys())
    )

    selected_plan = plan_lookup.get(selected)

    if selected_plan is None:

        st.error(
            "Recovery plan unavailable."
        )

        st.stop()

    step = selected_plan["steps"][1]

    st.write(
        "Action:",
        step["action"]
    )

    st.write(
        "Risk:",
        step["risk"]
    )

    st.write(
        "Rollback:",
        step["rollback"]
    )

    if step["approval_required"] is not True:

        st.error(
            "Invalid approval configuration"
        )

        st.stop()

    detail = engine_lookup.get(
        selected, {}
    )

    eligible = (
        detail.get("triggered") is True
        and detail.get("status")
        != "NEEDS_INVESTIGATION"
    )

    if not eligible:

        st.warning(
            "Recovery unavailable without "
            "confirmed incident evidence."
        )

    with st.form(
        "approval_form",
        clear_on_submit=True
    ):

        approver = st.text_input(
            "Approver Name"
        )

        approval = st.checkbox(
            "I approve this local recovery simulation",
            key=f"approve_{selected}"
        )

        submitted = st.form_submit_button(
            "Submit Recovery Decision",
            disabled=not eligible
        )

    if submitted:

        if not approver.strip():

            st.error(
                "Enter the approver name."
            )

        elif not eligible:

            st.error(
                "Incident evidence is insufficient."
            )

        else:

            try:

                result = recover(
                    selected,
                    approver,
                    approval
                )

                if result["status"] == "RESOLVED":

                    st.success(
                        result["status"]
                    )

                else:

                    st.info(
                        result["status"]
                    )

                st.json(result)

            except Exception as error:

                st.error(str(error))

    st.divider()

    st.subheader(
        "Before and After Verification"
    )

    comparison = []

    for incident, action in ACTIONS.items():

        registry = (
            RECOVERY
            / batch_id
            / action
            / "registry.json"
        )

        if registry.exists():

            record = load_json(registry)

            comparison.append({

                "Incident": incident,

                "Before": record[
                    "before"
                ]["rows"],

                "After": record[
                    "after"
                ]["rows"],

                "Missing After": record[
                    "after"
                ]["missing"],

                "Duplicates After": record[
                    "after"
                ]["duplicates"],

                "Status": record["status"]
            })

    if comparison:

        comparison_df = pd.DataFrame(
            comparison
        )

        st.dataframe(
            comparison_df,
            hide_index=True,
            width="stretch"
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
            width="stretch"
        )

        st.download_button(
            "Download Recovery Verification",
            comparison_df.to_csv(index=False),
            "recovery_verification.csv",
            "text/csv"
        )

    else:

        st.info(
            "No recovery simulations completed yet."
        )


# ==========================================================
# PAGE 8 - AUDIT HISTORY
# ==========================================================

elif page == "Audit History":

    st.title(
        "Approval and Audit History"
    )

    if audit.empty:

        st.info(
            "No recovery events recorded."
        )

    else:

        c1, c2, c3, c4 = st.columns(4)

        c1.metric(
            "Blocked",
            int(
                audit["status"]
                .str.startswith("BLOCKED")
                .sum()
            )
        )

        c2.metric(
            "Resolved",
            int(
                (audit["status"] == "RESOLVED").sum()
            )
        )

        c3.metric(
            "Skipped",
            int(
                audit["status"]
                .str.startswith("SKIPPED")
                .sum()
            )
        )

        c4.metric(
            "Total Events",
            len(audit)
        )

        st.divider()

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
            width="stretch"
        )

        audit_summary = (
            audit["status"]
            .value_counts()
            .reset_index()
        )

        audit_summary.columns = [
            "Status",
            "Count"
        ]

        fig = px.pie(
            audit_summary,
            names="Status",
            values="Count",
            hole=0.60,
            title="Recovery Decision Distribution",
            color="Status",
            color_discrete_map={
                "BLOCKED": "#DC3545",
                "RESOLVED": "#008C83",
                "SKIPPED - already verified": "#F4A62A"
            }
        )

        st.plotly_chart(
            fig,
            width="stretch"
        )

        st.download_button(
            "Download Audit Report",
            audit.to_csv(index=False),
            "audit_report.csv",
            "text/csv"
        )