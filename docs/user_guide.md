# Spark Watch User Guide

## Roles

- **Administrator (`admin`)**: Full community management — assets, meter thresholds, tariffs, goals, device keys, staff/resident provisioning, real workspaces, work orders, alerts, complaints, reports, and forecasting.
- **Facility Manager (`facility_manager`)**: Scoped strictly to their assigned building — manual/CSV readings, demo simulation (in DEMO workspaces), alert scans/resolution, work orders, repair verification, and complaints for their building.
- **Resident (`resident`)**: Scoped strictly to their assigned unit — personal usage dashboard, billing estimator, sustainability goals, reports, and submitting/tracking/commenting on their own private complaints.

## Typical Operational Workflow

1. **Overview (`/dashboard`)**: Review electricity (kWh), water (L), estimated slab bill, electricity carbon footprint, open alerts, goals, and complaint counts.
2. **Live Monitor (`/live_monitor`)**: Observe live cursor-based telemetry; on DEMO workspaces, inject a normal, spike, or 3-hour water leak scenario to test detection end-to-end.
3. **Alert Centre (`/alerts`)**: Review causal anomaly alerts with actual vs expected baselines, run smart scans, configure thresholds, or escalate alerts into maintenance work orders.
4. **Operations Centre (`/operations`)**: Track meter freshness (reporting / stale / no-data), progress work orders (`open -> in_progress -> closed` with repair documentation), run 24-hour before/after repair verification, issue meter-scoped `X-Device-Key` credentials, provision staff, or launch a blank REAL property workspace.
5. **Analytics & Forecast (`/analytics`)**: Compare buildings, run Society 30-day forecasts, or upload any external Daily/Hourly CSV for independent, non-persisted 30-day forecasting.
6. **Complaints (`/complaints`)**: Submit tickets, search/filter by status, post comments, assign authorized staff, and review the full chronological activity timeline.
