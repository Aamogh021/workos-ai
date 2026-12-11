# Acme Corp Engineering Architecture & Incident Runbook

## System Overview

Acme Corp runs a microservices platform behind a single API gateway. The
gateway terminates TLS, applies rate limiting and authentication checks,
and routes traffic to domain services by path prefix. Internal services
communicate over HTTP/JSON with strongly typed contracts versioned at
the gateway edge.

| Service | Responsibility | Owner |
| --- | --- | --- |
| api-gateway | TLS termination, routing, rate limits, auth propagation | Platform |
| payments-api | Checkout, refunds, ledger posting | Payments |
| identity-service | Sessions, tokens, organisation invites | Platform |
| billing-worker | Invoicing, dunning, revenue recognition | Finance Eng |
| search-indexer | Document embedding and index maintenance | AI Platform |
| audit-stream | Append-only audit event ingestion | Security |

## Microservices Topology

Each service owns its database schema and publishes domain events to the
internal event bus. Synchronous calls are limited to read paths with
strict latency budgets; write paths use the outbox pattern so state
changes and events commit atomically. The API gateway is the only
ingress point: services are never reachable directly from the public
internet, and service-to-service calls carry a propagated trace context
plus the caller's organisation claim for row-level authorisation checks.

## API Gateway Configuration

- Routing: longest-prefix match with per-route timeouts (default 5s,
  streaming routes 120s).
- Rate limiting: per-organisation token buckets (default 600 req/min,
  burst 900) with `429` responses carrying `Retry-After`.
- Authentication: bearer access tokens validated at the edge; rejected
  requests never reach upstream services.
- Request IDs: minted at the gateway and propagated on every hop;
  logs and traces are correlated by this ID.

## Latency SLOs

Errors budgets are tracked per golden signal. Customer-facing SLOs for
the next two quarters:

| Signal | SLO | Window | Alert threshold |
| --- | --- | --- | --- |
| Gateway availability | 99.95% | 30 days | burn rate 2x for 1h |
| API latency p50 | < 120 ms | 30 days | p50 > 180 ms for 15m |
| API latency p95 | < 350 ms | 30 days | p95 > 500 ms for 15m |
| API latency p99 | < 900 ms | 30 days | p99 > 1200 ms for 15m |
| Payments success rate | 99.9% | 30 days | failure rate > 0.5% for 5m |

Latency SLO violations page the owning service on-call. Two consecutive
weeks above the p95 latency SLO freeze feature deploys for that service
until the regression is explained and the error budget recovers.

## Incident Runbook

### Sev-1: Payments Degradation

1. Confirm scope from the payments success-rate dashboard and gateway
   error breakdown by route.
2. Check the most recent deploy diffs for payments-api and
   billing-worker; identify the first bad deploy by request ID traces.
3. If a deploy correlates with the regression, roll back via the
   gateway canary controls and announce in `#incidents`.
4. Verify ledger integrity: no duplicate postings, outbox drained.
5. Open a follow-up issue tagged `sev1-followup` with timeline,
   impact, and corrective actions before closing the incident.

### Sev-2: Search Index Lag

1. Check indexer consumer lag per organisation partition.
2. If lag exceeds 10 minutes, scale indexer replicas and pause
   non-essential backfills.
3. Validate embedding model version consistency across replicas.

### General Rules

- Declare the incident severity within 15 minutes of detection.
- One incident commander per incident; updates every 30 minutes.
- Blameless postmortems are required for Sev-1 and Sev-2 within
  three business days.
