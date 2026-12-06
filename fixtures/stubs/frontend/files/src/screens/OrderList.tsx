import { useOrders } from '../api/client';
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
