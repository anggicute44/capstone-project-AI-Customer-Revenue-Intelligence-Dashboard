import { useState } from "react";
import { X } from "lucide-react";
import { ApiChart, ApiState, DateRangeFields } from "../components/ApiData";
import useApi from "../hooks/useApi";
import { formatCount, formatCurrency } from "../utils/format";

const INPUT_CLASS =
  "w-full rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm text-[#52677F]";

function unavailable(language) {
  return language === "Bahasa Indonesia" ? "Data Tidak Tersedia" : "Data Not Available";
}

function Table({ columns, rows, emptyMessage, rowKey }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-left text-sm">
        <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
          <tr>
            {columns.map((column) => (
              <th key={column.key} className="px-4 py-3">{column.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length ? rows.map((row, index) => (
            <tr key={rowKey(row, index)} className="border-t border-[#E3E8EF]">
              {columns.map((column) => (
                <td key={column.key} className="px-4 py-3">
                  {column.render ? column.render(row) : row[column.key] ?? "—"}
                </td>
              ))}
            </tr>
          )) : (
            <tr>
              <td colSpan={columns.length} className="px-4 py-8 text-center text-[#8290A1]">
                {emptyMessage}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function Panel({ title, children, description }) {
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h2 className="font-semibold text-[#011D3F]">{title}</h2>
      {description && <p className="mt-1 text-sm leading-6 text-[#52677F]">{description}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function TransactionDetail({ path, transactionId, language, onClose }) {
  const isID = language === "Bahasa Indonesia";
  const request = useApi(`${path}/transactions/${encodeURIComponent(transactionId)}`);
  const detail = request.data || {};
  const items = detail.items || [];
  const itemColumns = [
    { key: "item_type", label: isID ? "Jenis" : "Type" },
    { key: "product_service_name", label: isID ? "Produk / Layanan" : "Product / Service" },
    { key: "category", label: isID ? "Kategori" : "Category" },
    { key: "quantity", label: isID ? "Jumlah" : "Quantity", render: (row) => formatCount(row.quantity) },
    { key: "unit_price", label: isID ? "Harga Satuan" : "Unit Price", render: (row) => formatCurrency(row.unit_price) },
    { key: "item_subtotal", label: isID ? "Subtotal Item" : "Item Subtotal", render: (row) => formatCurrency(row.item_subtotal) },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#011D3F]/50 p-4" role="presentation">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="transaction-detail-title"
        className="max-h-[90vh] w-full max-w-5xl overflow-y-auto rounded-xl bg-white p-5 shadow-xl"
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="transaction-detail-title" className="text-lg font-semibold text-[#011D3F]">
              {isID ? "Detail Transaksi" : "Transaction Detail"}
            </h2>
            <p className="mt-1 text-sm text-[#52677F]">{transactionId}</p>
          </div>
          <button type="button" onClick={onClose} aria-label={isID ? "Tutup detail transaksi" : "Close transaction detail"} className="rounded-md border border-[#DCE3EC] p-2 text-[#52677F]">
            <X size={18} />
          </button>
        </div>
        <div className="mt-4">
          <ApiState loading={request.loading} error={request.error} retry={request.retry} language={language} />
        </div>
        {request.data && (
          <div className="mt-4 space-y-5">
            <Panel title={isID ? "Ringkasan Transaksi" : "Transaction Summary"}>
              <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {[
                  ["Customer ID", detail.original_customer_id],
                  ["Golden Customer ID", detail.golden_customer_id],
                  [isID ? "Tanggal" : "Date", detail.transaction_date],
                  ["Branch", detail.branch_name || detail.branch_id],
                  [isID ? "Status Transaksi" : "Transaction Status", detail.transaction_status],
                  [isID ? "Metode Pembayaran" : "Payment Method", detail.payment_method],
                  [isID ? "Status Pembayaran" : "Payment Status", unavailable(language)],
                  [isID ? "Nilai Kotor" : "Gross Amount", formatCurrency(detail.gross_amount)],
                  [isID ? "Diskon" : "Discount", formatCurrency(detail.discount_amount)],
                  [isID ? "Nilai Bersih" : "Net Amount", formatCurrency(detail.net_amount)],
                  [isID ? "Subtotal Item" : "Item Line Subtotal", detail.item_line_subtotal == null ? unavailable(language) : formatCurrency(detail.item_line_subtotal)],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-lg bg-[#F7F9FC] p-3">
                    <dt className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</dt>
                    <dd className="mt-1 break-words text-sm font-semibold text-[#172033]">{value ?? "—"}</dd>
                  </div>
                ))}
              </dl>
            </Panel>
            {!detail.item_subtotal_matches_header_net && detail.item_subtotal_matches_header_net !== null && (
              <p role="status" className="rounded-lg border border-[#F1D6A8] bg-[#FFF8EF] px-4 py-3 text-sm text-[#87521A]">
                {isID
                  ? "Subtotal item berbeda dari nilai bersih header. Kedua nilai ditampilkan sesuai sumber dan tidak disamakan."
                  : "Item subtotal differs from the header net amount. Both source values are shown without adjustment."}
              </p>
            )}
            <Panel title={isID ? "Item Transaksi" : "Transaction Items"}>
              <Table
                columns={itemColumns}
                rows={items}
                rowKey={(row, index) => `${row.item_type}-${row.item_code}-${index}`}
                emptyMessage={isID ? "Tidak ada item transaksi." : "No transaction items."}
              />
            </Panel>
          </div>
        )}
      </section>
    </div>
  );
}

export default function CustomerTransactionHistory({ goldenCustomerId, language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const customerPath =
    `/api/crm/customers/by-golden-id/${encodeURIComponent(goldenCustomerId)}`;
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [branchId, setBranchId] = useState("");
  const [transactionStatus, setTransactionStatus] = useState("");
  const [sort, setSort] = useState("transaction_date:desc");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [purchaseOffset, setPurchaseOffset] = useState(0);
  const [selectedTransaction, setSelectedTransaction] = useState(null);
  const limit = 20;

  const summaryRequest = useApi(`${customerPath}/transactions/summary`);
  const [sortBy, sortOrder] = sort.split(":");
  const transactionRequest = useApi(`${customerPath}/transactions`, {
    start_date: startDate || undefined,
    end_date: endDate || undefined,
    branch_id: branchId,
    transaction_status: transactionStatus,
    search,
    sort_by: sortBy,
    sort_order: sortOrder,
    limit,
    offset,
  });
  const purchaseRequest = useApi(`${customerPath}/purchase-history`, {
    limit,
    offset: purchaseOffset,
  });
  const trendRequest = useApi(`${customerPath}/spending-trend`, {
    start_date: startDate || undefined,
    end_date: endDate || undefined,
  });

  const summary = summaryRequest.data?.summary || {};
  const filterOptions = summaryRequest.data?.filter_options || {};
  const purchaseBehavior = summaryRequest.data?.purchase_behavior || {};
  const transactions = transactionRequest.data?.items || [];
  const purchases = purchaseRequest.data?.items || [];
  const trends = trendRequest.data?.items || [];
  const transactionTotal = transactionRequest.data?.total || 0;
  const purchaseTotal = purchaseRequest.data?.total || 0;

  function applySearch(event) {
    event.preventDefault();
    setSearch(searchInput.trim());
    setOffset(0);
  }

  function clearFilters() {
    setStartDate("");
    setEndDate("");
    setBranchId("");
    setTransactionStatus("");
    setSort("transaction_date:desc");
    setSearchInput("");
    setSearch("");
    setOffset(0);
  }

  // A Golden ID can hold several CRM IDs (e.g. after a same-person review): show where each transaction comes from.
  const linkedIds = summaryRequest.data?.linked_customer_ids || [];
  const transactionColumns = [
    { key: "transaction_id", label: "Transaction ID" },
    ...(linkedIds.length > 1 ? [{ key: "source_customer_id", label: isID ? "ID CRM sumber" : "Source CRM ID" }] : []),
    { key: "transaction_date", label: isID ? "Tanggal" : "Date" },
    { key: "branch_name", label: isID ? "Cabang" : "Branch", render: (row) => row.branch_name || row.branch_id || "—" },
    { key: "product_service_summary", label: isID ? "Ringkasan Produk / Layanan" : "Product / Service Summary" },
    { key: "total_quantity", label: isID ? "Kuantitas" : "Quantity", render: (row) => row.total_quantity == null ? unavailable(language) : formatCount(row.total_quantity) },
    { key: "net_amount", label: isID ? "Nilai Transaksi (Net)" : "Transaction Amount (Net)", render: (row) => formatCurrency(row.net_amount) },
    { key: "transaction_status", label: isID ? "Status" : "Status" },
    { key: "payment_status", label: isID ? "Status Pembayaran" : "Payment Status", render: () => unavailable(language) },
    {
      key: "details",
      label: isID ? "Detail" : "Details",
      render: (row) => (
        <button type="button" onClick={() => setSelectedTransaction(row.transaction_id)} className="font-semibold text-[#1455A0] underline">
          {isID ? "Lihat Detail" : "View Details"}
        </button>
      ),
    },
  ];

  const purchaseColumns = [
    { key: "product_service_name", label: isID ? "Produk / Layanan" : "Product / Service" },
    { key: "item_type", label: isID ? "Jenis" : "Type" },
    { key: "category", label: isID ? "Kategori" : "Category", render: (row) => row.category ?? unavailable(language) },
    { key: "total_quantity_purchased", label: isID ? "Total Kuantitas" : "Total Quantity", render: (row) => formatCount(row.total_quantity_purchased) },
    { key: "purchase_frequency", label: isID ? "Frekuensi Transaksi" : "Transaction Frequency", render: (row) => formatCount(row.purchase_frequency) },
    { key: "total_item_subtotal", label: isID ? "Subtotal Item" : "Item Subtotal", render: (row) => formatCurrency(row.total_item_subtotal) },
    { key: "last_purchase_date", label: isID ? "Pembelian Terakhir" : "Last Purchase" },
  ];

  return (
    <div className="space-y-5">
      {linkedIds.length > 1 && (
        <p role="status" className="rounded-lg border border-[#D5E5F4] bg-[#F8FBFF] px-4 py-3 text-sm text-[#36506B]">
          {isID
            ? `Riwayat ini menggabungkan ${linkedIds.length} ID CRM yang tertaut ke Golden ID yang sama: ${linkedIds.join(", ")}.`
            : `This history combines ${linkedIds.length} CRM IDs linked to the same Golden ID: ${linkedIds.join(", ")}.`}
        </p>
      )}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {[
          [isID ? "Total Transaksi" : "Total Transactions", summary.total_transactions == null ? unavailable(language) : formatCount(summary.total_transactions)],
          [isID ? "Transaksi Selesai" : "Completed Transactions", summary.completed_transactions == null ? unavailable(language) : formatCount(summary.completed_transactions)],
          [isID ? "Total Pengeluaran (Net)" : "Total Spending (Net)", summary.total_spending == null ? unavailable(language) : formatCurrency(summary.total_spending)],
          [isID ? "Rata-rata Nilai Transaksi" : "Average Transaction Value", summary.average_transaction_value == null ? unavailable(language) : formatCurrency(summary.average_transaction_value)],
          [isID ? "Transaksi Pertama (Selesai)" : "First Completed Transaction", summary.first_transaction_date || unavailable(language)],
          [isID ? "Transaksi Terakhir (Selesai)" : "Last Completed Transaction", summary.last_transaction_date || unavailable(language)],
        ].map(([label, value]) => (
          <div key={label} className="rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
            <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</p>
            <p className="mt-2 break-words text-lg font-semibold text-[#011D3F]">{value}</p>
          </div>
        ))}
      </div>

      <ApiState
        loading={summaryRequest.loading}
        error={summaryRequest.error}
        retry={summaryRequest.retry}
        language={language}
      />

      <div className="rounded-lg border border-[#F1D6A8] bg-[#FFF8EF] px-4 py-3 text-sm text-[#87521A]">
        {isID
          ? "Status pembayaran tidak tersedia pada sumber. Ringkasan pengeluaran memakai final_amount dari header transaksi selesai; subtotal item tidak menggantikannya."
          : "Payment status is absent from the source. Spending uses final_amount from completed transaction headers; item subtotals are not substituted."}
      </div>

      <Panel
        title={isID ? "Perilaku Pembelian (Deskriptif)" : "Purchase Behavior (Descriptive)"}
        description={isID
          ? "Frekuensi berdasarkan transaksi selesai; tidak menghasilkan propensity atau rekomendasi."
          : "Frequency is based on completed transactions; this does not produce propensity or recommendations."}
      >
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg bg-[#F7F9FC] p-4">
              <dt className="text-xs font-semibold uppercase tracking-wide text-[#718198]">
                {isID ? "Frekuensi Pembelian" : "Purchase Frequency"}
              </dt>
              <dd className="mt-2 text-sm font-semibold text-[#172033]">
                {summary.completed_transactions == null ? unavailable(language) : formatCount(summary.completed_transactions)}
              </dd>
            </div>
            <div className="rounded-lg bg-[#F7F9FC] p-4">
              <dt className="text-xs font-semibold uppercase tracking-wide text-[#718198]">
                {isID ? "Pembelian Terbaru" : "Most Recent Purchase"}
              </dt>
              <dd className="mt-2 text-sm font-semibold text-[#172033]">
                {summary.last_transaction_date || unavailable(language)}
              </dd>
            </div>
            <div className="rounded-lg bg-[#F7F9FC] p-4">
              <dt className="text-xs font-semibold uppercase tracking-wide text-[#718198]">
                {isID ? "Rata-rata Pengeluaran per Transaksi Selesai" : "Average Spend per Completed Transaction"}
              </dt>
              <dd className="mt-2 text-sm font-semibold text-[#172033]">
                {summary.average_transaction_value == null ? unavailable(language) : formatCurrency(summary.average_transaction_value)}
              </dd>
            </div>
            <div className="rounded-lg bg-[#F7F9FC] p-4">
              <dt className="text-xs font-semibold uppercase tracking-wide text-[#718198]">
                {isID ? "Cabang Paling Sering (Transaksi Selesai)" : "Most Used Branch (Completed Transactions)"}
              </dt>
              <dd className="mt-2 text-sm font-semibold text-[#172033]">
                {purchaseBehavior.preferred_branch_status === "AVAILABLE"
                  ? purchaseBehavior.preferred_branch.branch_name || purchaseBehavior.preferred_branch.branch_id
                  : purchaseBehavior.preferred_branch_status === "AMBIGUOUS"
                    ? isID ? "Imbang — tidak dipilih" : "Tied — not selected"
                    : unavailable(language)}
              </dd>
            </div>
          </dl>
          <div>
            <p className="mb-2 text-sm font-semibold text-[#52677F]">
              {isID ? "Distribusi kuantitas item selesai" : "Completed Item Quantity Distribution"}
            </p>
            <ApiChart
              data={purchaseBehavior.product_purchase_distribution || []}
              categoryKey="item_type"
              series={[{ key: "total_quantity", name: isID ? "Kuantitas" : "Quantity", color: "#1455A0" }]}
              language={language}
              valueFormatter={formatCount}
              emptyMessage={unavailable(language)}
            />
          </div>
        </div>
      </Panel>

      <Panel title={isID ? "Tren Pengeluaran Bulanan" : "Monthly Spending Trend"}>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <DateRangeFields
            language={language}
            startDate={startDate}
            endDate={endDate}
            onStartDate={(value) => { setStartDate(value); setOffset(0); }}
            onEndDate={(value) => { setEndDate(value); setOffset(0); }}
          />
        </div>
        <ApiState
          loading={trendRequest.loading}
          error={trendRequest.error}
          retry={trendRequest.retry}
          empty={!trendRequest.loading && !trendRequest.error && trends.length === 0}
          language={language}
        />
        {trends.length > 0 && (
          <div className="mt-5 grid grid-cols-1 gap-5 xl:grid-cols-2">
            <div>
              <p className="mb-2 text-sm font-semibold text-[#52677F]">{isID ? "Pengeluaran net bulanan" : "Monthly Net Spending"}</p>
              <ApiChart
                data={trends}
                categoryKey="period_start"
                series={[{ key: "monthly_spending", name: isID ? "Pengeluaran" : "Spending", color: "#1455A0" }]}
                language={language}
                valueFormatter={formatCurrency}
              />
            </div>
            <div>
              <p className="mb-2 text-sm font-semibold text-[#52677F]">{isID ? "Jumlah transaksi selesai bulanan" : "Monthly Completed Transactions"}</p>
              <ApiChart
                data={trends}
                categoryKey="period_start"
                series={[{ key: "monthly_transaction_count", name: isID ? "Transaksi" : "Transactions", color: "#28A879" }]}
                language={language}
                valueFormatter={formatCount}
              />
            </div>
          </div>
        )}
        {trends.length > 0 && (
          <div className="mt-5 overflow-x-auto">
            <Table
              columns={[
                { key: "period_start", label: isID ? "Periode" : "Period" },
                { key: "monthly_spending", label: isID ? "Pengeluaran Net" : "Net Spending", render: (row) => formatCurrency(row.monthly_spending) },
                { key: "monthly_transaction_count", label: isID ? "Jumlah Transaksi" : "Transaction Count", render: (row) => formatCount(row.monthly_transaction_count) },
                { key: "average_transaction_value", label: isID ? "Rata-rata Nilai" : "Average Value", render: (row) => formatCurrency(row.average_transaction_value) },
                { key: "spending_growth", label: isID ? "Pertumbuhan" : "Growth", render: (row) => row.spending_growth == null ? unavailable(language) : `${(Number(row.spending_growth) * 100).toFixed(2)}%` },
              ]}
              rows={trends}
              rowKey={(row) => row.period_start}
              emptyMessage={unavailable(language)}
            />
          </div>
        )}
      </Panel>

      <Panel title={isID ? "Riwayat Transaksi" : "Transaction History"}>
        <form onSubmit={applySearch} className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Cari ID Transaksi" : "Search Transaction ID"}</span>
            <input value={searchInput} onChange={(event) => setSearchInput(event.target.value)} className={INPUT_CLASS} />
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Cabang" : "Branch"}</span>
            <select value={branchId} onChange={(event) => { setBranchId(event.target.value); setOffset(0); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua cabang" : "All branches"}</option>
              {(filterOptions.branches || []).map((branch) => (
                <option key={branch.branch_id} value={branch.branch_id}>{branch.branch_name || branch.branch_id}</option>
              ))}
            </select>
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Status Transaksi" : "Transaction Status"}</span>
            <select value={transactionStatus} onChange={(event) => { setTransactionStatus(event.target.value); setOffset(0); }} className={INPUT_CLASS}>
              <option value="">{isID ? "Semua status" : "All statuses"}</option>
              {(filterOptions.statuses || []).map((status) => <option key={status} value={status}>{status}</option>)}
            </select>
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Urutkan" : "Sort by"}</span>
            <select value={sort} onChange={(event) => { setSort(event.target.value); setOffset(0); }} className={INPUT_CLASS}>
              <option value="transaction_date:desc">{isID ? "Tanggal terbaru" : "Date: newest"}</option>
              <option value="transaction_date:asc">{isID ? "Tanggal terlama" : "Date: oldest"}</option>
              <option value="amount:desc">{isID ? "Nilai tertinggi" : "Amount: highest"}</option>
              <option value="amount:asc">{isID ? "Nilai terendah" : "Amount: lowest"}</option>
            </select>
          </label>
          <div className="flex items-end gap-2 md:col-span-2 xl:col-span-4">
            <button type="submit" className="rounded-md bg-[#1455A0] px-4 py-2.5 text-sm font-semibold text-white">
              {isID ? "Cari" : "Search"}
            </button>
            <button type="button" onClick={clearFilters} className="rounded-md border border-[#DCE3EC] px-4 py-2.5 text-sm font-semibold text-[#52677F]">
              {isID ? "Hapus filter" : "Clear filters"}
            </button>
            <span className="ml-auto self-center text-xs text-[#8290A1]">
              {formatCount(transactionTotal)} {isID ? "transaksi" : "transactions"}
            </span>
          </div>
        </form>
        <div className="mt-4">
          <ApiState
            loading={transactionRequest.loading}
            error={transactionRequest.error}
            retry={transactionRequest.retry}
            empty={!transactionRequest.loading && !transactionRequest.error && transactions.length === 0}
            language={language}
          />
          {!transactionRequest.error && (
            <Table
              columns={transactionColumns}
              rows={transactions}
              rowKey={(row) => row.transaction_id}
              emptyMessage={isID ? "Tidak ada transaksi untuk filter ini." : "No transactions match these filters."}
            />
          )}
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" disabled={offset === 0 || transactionRequest.loading} onClick={() => setOffset((value) => Math.max(0, value - limit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">
            {isID ? "Sebelumnya" : "Previous"}
          </button>
          <button type="button" disabled={offset + transactions.length >= transactionTotal || transactionRequest.loading} onClick={() => setOffset((value) => value + limit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">
            {isID ? "Berikutnya" : "Next"}
          </button>
        </div>
      </Panel>

      <Panel
        title={isID ? "Riwayat Pembelian Produk & Layanan" : "Product & Service Purchase History"}
        description={isID
          ? "Diurutkan berdasarkan frekuensi transaksi selesai. Pengeluaran menggunakan subtotal item dan tidak disamakan dengan revenue header."
          : "Sorted by completed transaction frequency. Spend uses item subtotals and is not equated with header revenue."}
      >
        <ApiState
          loading={purchaseRequest.loading}
          error={purchaseRequest.error}
          retry={purchaseRequest.retry}
          empty={!purchaseRequest.loading && !purchaseRequest.error && purchases.length === 0}
          language={language}
        />
        {!purchaseRequest.error && (
          <Table
            columns={purchaseColumns}
            rows={purchases}
            rowKey={(row) => `${row.item_type}-${row.item_code}`}
            emptyMessage={isID ? "Tidak ada pembelian selesai." : "No completed purchases."}
          />
        )}
        <div className="mt-4 flex items-center justify-between gap-3">
          <span className="text-xs text-[#8290A1]">
            {formatCount(purchaseTotal)} {isID ? "produk/layanan" : "products/services"}
          </span>
          <div className="flex gap-2">
            <button type="button" disabled={purchaseOffset === 0 || purchaseRequest.loading} onClick={() => setPurchaseOffset((value) => Math.max(0, value - limit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">
              {isID ? "Sebelumnya" : "Previous"}
            </button>
            <button type="button" disabled={purchaseOffset + purchases.length >= purchaseTotal || purchaseRequest.loading} onClick={() => setPurchaseOffset((value) => value + limit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">
              {isID ? "Berikutnya" : "Next"}
            </button>
          </div>
        </div>
      </Panel>

      {selectedTransaction && (
        <TransactionDetail
          path={customerPath}
          transactionId={selectedTransaction}
          language={language}
          onClose={() => setSelectedTransaction(null)}
        />
      )}
    </div>
  );
}
