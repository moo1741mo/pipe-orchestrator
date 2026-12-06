import { describe, expect, it } from 'vitest';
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
