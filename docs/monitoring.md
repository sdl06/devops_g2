# Monitoring

Both services run on Azure Container Apps. Everything they print to stdout goes to the Log
Analytics workspace of the Container Apps environment, in the `ContainerAppConsoleLogs_CL`
table. We log at INFO level and never log request bodies, to keep the volume (and cost) low.

Dashboard: [EasyPay Monitoring Dashboard](https://portal.azure.com/#@teciehst.onmicrosoft.com/dashboard/arm/subscriptions/e0b9cada-61bc-4b5a-bd7a-52c606726b3b/resourcegroups/rg-sdd-3a/providers/microsoft.portal/dashboards/4de6359f-adb0-4ccf-8368-2734288b326c)


## What the log lines look like

Bill Service (our own middleware in `app/main.py`):

```
2026-11-30 21:04:11,532 INFO method=GET path=/bills/12 status=200 duration_ms=18.4
```

Split Service (gunicorn access log):

```
service=split method=GET path=/api/bills/12/balance status=200 duration_ms=18
```

Gunicorn records duration in whole milliseconds. The query also counts older Split Service
access logs, which did not include duration.

## Queries

All queries are for the last 24 hours. Change `ago(24h)` to look further back.
If your workspace uses the newer table, replace `ContainerAppConsoleLogs_CL` with
`ContainerAppConsoleLogs`, `Log_s` with `Log` and `ContainerAppName_s` with `ContainerAppName`.

### Requests from both services (used by the other queries)

```kusto
let requests = union
    (ContainerAppConsoleLogs_CL
        | where Log_s contains "duration_ms="
        | parse Log_s with * "method=" method " path=" path " status=" status:int " duration_ms=" duration_ms:real
        | extend service = iff(Log_s startswith "service=split ", "split", "bill")),
    (ContainerAppConsoleLogs_CL
        | where Log_s has "HTTP/1." and Log_s !contains "duration_ms="
        | parse Log_s with * '"' method " " path " HTTP/" * '" ' status:int " " *
        | extend service = "split", duration_ms = real(null))
    | where isnotempty(method)
    | project TimeGenerated, service, method, path, status, duration_ms;
requests
| where TimeGenerated > ago(24h)
| take 50
```

Save this as a function called `EasyPayRequests` (Save > Save as function) so the next
queries can use it.

### Request count

```kusto
EasyPayRequests
| where TimeGenerated > ago(24h)
| summarize requests = count() by service, bin(TimeGenerated, 15m)
| render timechart
```

### Error rate (5xx)

```kusto
EasyPayRequests
| where TimeGenerated > ago(24h)
| summarize error_rate_pct = round(100.0 * countif(status >= 500) / count(), 2)
    by service, bin(TimeGenerated, 15m)
| render timechart
```

4xx are left out on purpose. A 409 is a guest losing a claim race, which is the app working
as designed, not an error.

### Response time

```kusto
EasyPayRequests
| where TimeGenerated > ago(24h) and isnotnull(duration_ms) and path != "/health"
| summarize p50 = percentile(duration_ms, 50), p95 = percentile(duration_ms, 95)
    by service, bin(TimeGenerated, 15m)
| render timechart
```

## SLO

**99% of `GET /bills/{id}` requests to the Bill Service succeed in under 500 ms, over 7 days.**

Why this one: every guest action (joining, claiming, the balance, settling) makes the Split
Service fetch the bill with `GET /bills/{id}`. If that call is slow or failing, the whole
guest page is slow or failing. A request counts as good if it returns a non-5xx status in
under 500 ms.

```kusto
EasyPayRequests
| where TimeGenerated > ago(7d)
| where service == "bill" and method == "GET" and path matches regex @"^/bills/\d+$"
| summarize total = count(),
            good = countif(status < 500 and duration_ms < 500)
| extend slo_pct = round(100.0 * good / total, 2),
         target_pct = 99.0,
         met = 100.0 * good / total >= 99.0
```

Cold starts: the apps scale to zero and the database pauses, so the first request after a
quiet period can take several seconds. Those requests count against the SLO. With little
traffic that can be enough to miss 99%, which is a real trade-off of running on the
cheapest settings.
