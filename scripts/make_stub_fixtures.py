#!/usr/bin/env python3
"""Generate the stub-agent fixtures: canned artifacts, scripted reviews, gate output.

The artifacts are synthetic content for the golden project. They exist so the M1
machinery has something shaped like real work to version, gate, bundle and review.
No client data is involved and nothing here is a model output.

    python3 scripts/make_stub_fixtures.py
"""
# ruff: noqa: E501  -- the fixture content is sample source code, kept readable
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
CATALOG = json.loads((FIXTURES / "catalog.json").read_text(encoding="utf-8"))

PRD = {
    "project": "golden-synthetic",
    "roles": [
        {"name": "owner", "permissions": ["order:create", "order:read", "order:cancel", "invoice:read"]},
        {"name": "operator", "permissions": ["order:read", "order:update_status"]},
    ],
    "entities": [
        {"name": "account", "tenant_key": True, "pii": ["billing_email"], "retention": "life of contract"},
        {"name": "order", "tenant_key": True, "pii": [], "retention": "7 years (tax)"},
        {"name": "attachment", "tenant_key": True, "pii": [], "retention": "2 years"},
    ],
    "stories": [
        {
            "id": "S1",
            "role": "owner",
            "story": "As an owner I can create an order with a total in minor units and attach one file.",
            "criteria": [
                "Given a valid order payload, when the owner submits it, then the order is stored with status draft.",
                "Given a total of 0, when the owner submits it, then the request is rejected with 422.",
            ],
        },
        {
            "id": "S2",
            "role": "operator",
            "story": "As an operator I can list my tenant's orders one page at a time.",
            "criteria": [
                "Given 60 orders, when the operator requests page 1 with page_size 20, then 20 rows and a next cursor are returned.",
                "Given an order from another tenant, when the operator requests it, then the response is 404.",
            ],
        },
    ],
    "nfrs": {
        "p95_latency_ms": 300,
        "availability": "99.5% monthly",
        "rpo_minutes": 15,
        "rto_minutes": 60,
        "peak_concurrent_users": 50,
        "retention": "see data inventory",
        "accessibility": "WCAG 2.2 AA",
    },
    "non_goals": [
        "No mobile application in release 1.",
        "No payment processing; totals are recorded, not charged.",
        "No multi-currency in release 1.",
    ],
    "open_questions": [],
    "assumptions": [{"text": "Orders are never hard-deleted before the tax retention period.", "owner": "client"}],
    "stack": {"frontend": "frontend-react", "backend": "backend-node"},
}

FEASIBILITY = {
    "flags": [
        {"id": "F1", "topic": "file upload", "flag": "10 MB uploads need object storage and a scanning decision",
         "decision": "accept", "note": "single bucket, size limit enforced at the edge"},
        {"id": "F2", "topic": "reporting", "flag": "cross-tenant reporting was requested in the intake call",
         "decision": "scope out", "note": "not in the confirmed requirements"},
        {"id": "F3", "topic": "stack", "flag": "the client asked for a coming_soon mobile pack",
         "decision": "reject", "note": "recorded as a waitlist request; web pair offered"},
    ]
}

SITEMAP = {
    "screens": [
        {"id": "order-list", "route": "/orders", "story": "S2",
         "states": ["loading", "empty", "error", "forbidden", "success"], "pagination": "cursor, 20 per page"},
        {"id": "order-create", "route": "/orders/new", "story": "S1",
         "states": ["loading", "error", "success"], "upload": "single attachment, 10 MB limit"},
    ],
    "flows": {"owner": ["order-list", "order-create"], "operator": ["order-list"]},
}

OPENAPI = """openapi: 3.1.0
info:
  title: Golden Synthetic Orders API
  version: 1.0.0
servers:
  - url: https://api.example.test
paths:
  /orders:
    get:
      operationId: listOrders
      security: [{ bearerAuth: [] }]
      parameters:
        - name: cursor
          in: query
          schema: { type: string }
        - name: page_size
          in: query
          schema: { type: integer, minimum: 1, maximum: 100, default: 20 }
      responses:
        '200':
          description: A page of orders
          content:
            application/json:
              schema:
                type: object
                properties:
                  items:
                    type: array
                    items: { $ref: '#/components/schemas/Order' }
                  next_cursor: { type: string, nullable: true }
        '403': { $ref: '#/components/responses/Problem' }
    post:
      operationId: createOrder
      security: [{ bearerAuth: [] }]
      parameters:
        - name: Idempotency-Key
          in: header
          required: true
          schema: { type: string }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/OrderCreate' }
      responses:
        '201':
          description: Created
          content:
            application/json:
              schema: { $ref: '#/components/schemas/Order' }
        '422': { $ref: '#/components/responses/Problem' }
components:
  securitySchemes:
    bearerAuth: { type: http, scheme: bearer, bearerFormat: JWT }
  responses:
    Problem:
      description: RFC 9457 problem
      content:
        application/problem+json:
          schema: { $ref: '#/components/schemas/Problem' }
  schemas:
    OrderCreate:
      type: object
      required: [total_minor, currency]
      properties:
        total_minor: { type: integer, minimum: 1 }
        currency: { type: string, enum: [USD] }
    Order:
      type: object
      properties:
        id: { type: string, format: uuid }
        total_minor: { type: integer }
        currency: { type: string }
        status: { type: string, enum: [draft, confirmed, cancelled] }
    Problem:
      type: object
      properties:
        type: { type: string }
        title: { type: string }
        status: { type: integer }
"""

SCHEMA_SQL = """-- 0001 orders
CREATE TABLE account (
    id uuid PRIMARY KEY,
    billing_email text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE "order" (
    id uuid PRIMARY KEY,
    account_id uuid NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    total_minor bigint NOT NULL CHECK (total_minor > 0),
    currency char(3) NOT NULL,
    status text NOT NULL CHECK (status IN ('draft', 'confirmed', 'cancelled')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX order_account_created_idx ON "order" (account_id, created_at DESC);

CREATE TABLE attachment (
    id uuid PRIMARY KEY,
    order_id uuid NOT NULL REFERENCES "order" (id) ON DELETE CASCADE,
    storage_key text NOT NULL,
    byte_size integer NOT NULL CHECK (byte_size <= 10485760)
);
"""

AUTHZ = {
    "endpoints": [
        {"operation": "listOrders", "role": "owner", "allowed": True, "ownership": "account_id = token.account_id"},
        {"operation": "listOrders", "role": "operator", "allowed": True, "ownership": "account_id = token.account_id"},
        {"operation": "createOrder", "role": "owner", "allowed": True, "ownership": "account_id = token.account_id"},
        {"operation": "createOrder", "role": "operator", "allowed": False, "ownership": "-"},
        {"operation": "getOrder", "role": "operator", "allowed": True, "ownership": "account_id = token.account_id"},
    ],
    "cross_tenant_cases": ["operator reads order of another account -> 404"],
}

BACKEND_SERVICE = """import { randomUUID } from 'node:crypto';
import type { Db } from '../db.js';
import type { OrderCreate, Order } from '../api/types.js';

export class OrdersService {
  constructor(private readonly db: Db) {}

  async list(accountId: string, cursor: string | null, pageSize: number): Promise<{ items: Order[]; next_cursor: string | null }> {
    const limit = Math.min(pageSize, 100);
    const rows = await this.db.query<Order>(
      'SELECT id, total_minor, currency, status FROM "order" WHERE account_id = $1 AND ($2::timestamptz IS NULL OR created_at < $2) ORDER BY created_at DESC LIMIT $3',
      [accountId, cursor, limit + 1],
    );
    const items = rows.slice(0, limit);
    return { items, next_cursor: rows.length > limit ? rows[limit].created_at ?? null : null };
  }

  async create(accountId: string, input: OrderCreate, idempotencyKey: string): Promise<Order> {
    return this.db.transaction(async (tx) => {
      const existing = await tx.queryOne<Order>('SELECT * FROM "order" WHERE account_id = $1 AND idempotency_key = $2', [accountId, idempotencyKey]);
      if (existing) return existing;
      const row = await tx.queryOne<Order>(
        'INSERT INTO "order" (id, account_id, total_minor, currency, status, idempotency_key) VALUES ($1, $2, $3, $4, $5, $6) RETURNING id, total_minor, currency, status',
        [randomUUID(), accountId, input.total_minor, input.currency, 'draft', idempotencyKey],
      );
      if (!row) throw new Error('insert returned no row');
      return row;
    });
  }
}
"""

BACKEND_TEST = """import { describe, expect, it } from 'vitest';
import { OrdersService } from './orders.service.js';

describe('OrdersService.list', () => {
  it('caps the page size and returns a next cursor when more rows exist', async () => {
    const db = fakeDbWithOrders(21);
    const page = await new OrdersService(db).list('acct-1', null, 1000);
    expect(page.items).toHaveLength(20);
    expect(page.next_cursor).not.toBeNull();
  });

  it('never returns orders from another account', async () => {
    const db = fakeDbWithOrders(3, { accountId: 'acct-2' });
    const page = await new OrdersService(db).list('acct-1', null, 20);
    expect(page.items).toHaveLength(0);
  });
});
"""

FRONTEND_SCREEN = """import { useOrders } from '../api/client';
import { EmptyState, ErrorState, Forbidden, Loading, PaginatedTable } from '../components';

export function OrderList() {
  const { data, error, isLoading, fetchNextPage, hasNextPage } = useOrders();
  if (isLoading) return <Loading label="Loading orders" />;
  if (error?.status === 403) return <Forbidden />;
  if (error) return <ErrorState message="Orders could not be loaded. Try again." onRetry={() => location.reload()} />;
  if (!data?.items.length) return <EmptyState title="No orders yet" action={{ label: 'Create order', href: '/orders/new' }} />;
  return (
    <PaginatedTable
      caption="Orders"
      rows={data.items}
      columns={[
        { key: 'id', label: 'Order' },
        { key: 'total_minor', label: 'Total', format: (v: number) => (v / 100).toFixed(2) },
        { key: 'status', label: 'Status' },
      ]}
      hasNextPage={Boolean(hasNextPage)}
      onNextPage={fetchNextPage}
    />
  );
}
"""

E2E = """import { expect, test } from '@playwright/test';

test('operator lists the first page of their own orders', async ({ page }) => {
  await page.goto('/orders');
  await expect(page.getByRole('table', { name: 'Orders' })).toBeVisible();
  await expect(page.getByRole('row')).toHaveCount(21);
  await expect(page.getByRole('button', { name: 'Next page' })).toBeEnabled();
});

test('operator cannot open another tenant order', async ({ page }) => {
  await page.goto('/orders/00000000-0000-0000-0000-000000000000');
  await expect(page.getByRole('heading', { name: 'Not found' })).toBeVisible();
});
"""

TRACEABILITY = {
    "S1": ["orders.spec.ts::owner creates an order", "orders.spec.ts::zero total is rejected"],
    "S2": ["orders.spec.ts::operator lists the first page of their own orders",
           "orders.spec.ts::operator cannot open another tenant order"],
}

ASVS = {
    "level": "ASVS 5.0 Level 1",
    "items": [
        {"id": "C7-01", "evidence": "auth.test.ts::rejects a token signed with the wrong key"},
        {"id": "C7-03", "evidence": "orders.test.ts::never returns orders from another account"},
        {"id": "C7-05", "evidence": "secrets-scan.log (gitleaks, full history)"},
        {"id": "C7-13", "evidence": "sbom.json + licence-list.md"},
    ],
    "waivers": [],
}

ASVS_FIXED = json.loads(json.dumps(ASVS))
ASVS_FIXED["items"][1]["evidence"] = "authz-runner.log::cross-tenant case operator/order -> 404"
ASVS_FIXED["waivers"] = [{"id": "W1", "reason": "Trivy finding on a build-only dependency, not shipped", "expires": "2027-01-31"}]

ACCEPTANCE = {
    "items": [
        {"requirement": "S1", "verified_by": "orders.spec.ts::owner creates an order", "result": "pass"},
        {"requirement": "S2", "verified_by": "orders.spec.ts::operator lists the first page of their own orders", "result": "pass"},
    ],
    "rollback": {"tested": True, "seconds": 42},
}

HANDOFF_README = """# Golden Synthetic Orders

## Setup
1. `docker compose up -d db`
2. `npm ci`
3. `npm run migrate`
4. `npm run dev`

## Test
`npm test` (unit) and `npm run e2e` (Playwright).

## Environment
DATABASE_URL, JWT_PUBLIC_KEY, S3_BUCKET, S3_ENDPOINT.
"""

KNOWN_LIMITATIONS = """- No multi-currency support in release 1 (non-goal).
- Order deletion is a status change; hard deletion is a later change request.
- Lighthouse score measured on a local build only.
"""

STAGE_FILES: dict[str, dict[str, str]] = {
    "requirements": {"prd.json": json.dumps(PRD, indent=2) + "\n",
                     "feasibility.json": json.dumps(FEASIBILITY, indent=2) + "\n"},
    "design": {"sitemap.json": json.dumps(SITEMAP, indent=2) + "\n"},
    "contract_schema": {"openapi.yaml": OPENAPI,
                        "migrations/0001_init.sql": SCHEMA_SQL,
                        "authz-matrix.json": json.dumps(AUTHZ, indent=2) + "\n"},
    "backend": {"src/orders/orders.service.ts": BACKEND_SERVICE,
                "src/orders/orders.test.ts": BACKEND_TEST},
    "frontend": {"src/screens/OrderList.tsx": FRONTEND_SCREEN},
    "integration": {"e2e/orders.spec.ts": E2E,
                    "traceability.json": json.dumps(TRACEABILITY, indent=2) + "\n"},
    "qa_security": {"asvs-checklist.json": json.dumps(ASVS, indent=2) + "\n"},
    "staging_acceptance": {"acceptance.json": json.dumps(ACCEPTANCE, indent=2) + "\n"},
    "handoff": {"README.md": HANDOFF_README,
                "known-limitations.md": KNOWN_LIMITATIONS},
}

REPAIR_FILES = {
    "qa_security": {"asvs-checklist.json": json.dumps(ASVS_FIXED, indent=2) + "\n"},
}

SCENARIOS = {
    "stages": {
        "requirements": {
            "gate_scenarios": [
                {
                    "failures": {
                        "G1-03": {
                            "status": "fail",
                            "duration_ms": 55,
                            "raw": "$ pipe-gate G1-03 --stage requirements\nprd.json:42: vague term \"user-friendly\" is not quantified\n",
                            "findings": [
                                {"severity": "blocker", "rule_id": "G1-03", "location": "prd.json:42",
                                 "message": "vague term \"user-friendly\" is not quantified"},
                            ],
                        }
                    }
                },
                {},
            ],
            "reviews": [{"verdict": "pass"}],
        },
        "backend": {"gate_scenarios": [{"scores": {"G4-04": 84.0, "G4-05": 91.5}}],
                    "reviews": [{"verdict": "pass"}]},
        "frontend": {"gate_scenarios": [{"scores": {"G5-05": 96.0, "G5-06": 100.0}}],
                     "reviews": [{"verdict": "pass"}]},
        "qa_security": {
            "gate_scenarios": [{"scores": {"G7-09": 100.0, "G7-10": 92.0}}],
            "reviews": [
                {
                    "verdict": "fail",
                    "defects": [
                        {"id": "D1", "severity": "blocker", "location": "qa_security/asvs-checklist.json",
                         "description": "C7-03 evidence points at a unit test that does not exercise a request",
                         "required_fix": "attach the authorization runner output for the cross-tenant case"},
                        {"id": "D2", "severity": "major", "location": "qa_security/asvs-checklist.json",
                         "description": "a Trivy finding is dropped with no waiver row",
                         "required_fix": "add a waiver with a reason and an expiry, or fix the finding"},
                    ],
                },
                {"verdict": "pass"},
            ],
        },
        "integration": {"gate_scenarios": [{"scores": {"G6-07": 100.0}}],
                        "reviews": [{"verdict": "pass"}]},
        "contract_schema": {"gate_scenarios": [{}], "reviews": [{"verdict": "pass"}]},
        "design": {"gate_scenarios": [{"scores": {"G2-04": 100.0}}], "reviews": [{"verdict": "pass"}]},
        "staging_acceptance": {"gate_scenarios": [{}], "reviews": [{"verdict": "pass"}]},
        "handoff": {"gate_scenarios": [{}], "reviews": [{"verdict": "pass"}]},
    }
}


def main() -> None:
    for stage_key, files in STAGE_FILES.items():
        directory = FIXTURES / "stubs" / stage_key
        for name, content in files.items():
            path = directory / "files" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        repair = REPAIR_FILES.get(stage_key)
        if repair:
            for name, content in repair.items():
                path = directory / "repair" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
        checklist = [
            {"id": item["id"], "status": "done",
             "evidence": f"{stage_key}/{next(iter(files))}#L1", "reason": ""}
            for item in CATALOG["checklists"][stage_key]
        ]
        output = {
            "files": list(files),
            "checklist": checklist,
            "assumptions": [],
            "asks": [],
            "contract_issues": [],
        }
        if repair:
            output["repair_files"] = list(repair)
            output["repair_change_log"] = {
                "D1": {"status": "fixed",
                       "change": "C7-03 evidence now points at the authorization runner log",
                       "verification": "G7-02 and G7-03 re-run; runner log attached"},
                "D2": {"status": "fixed",
                       "change": "waiver W1 added with a reason and an expiry date",
                       "verification": "G7-04 re-run with the waiver table"},
            }
        (directory / "output.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")

    (FIXTURES / "stubs" / "scenarios.json").write_text(
        json.dumps(SCENARIOS, indent=2) + "\n", encoding="utf-8")
    print("wrote stub fixtures for", len(STAGE_FILES), "stages")


if __name__ == "__main__":
    main()
