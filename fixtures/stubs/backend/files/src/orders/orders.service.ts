import { randomUUID } from 'node:crypto';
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
