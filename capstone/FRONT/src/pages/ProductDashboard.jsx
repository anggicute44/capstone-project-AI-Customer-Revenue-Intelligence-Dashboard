import { useMemo, useState } from "react";
import {
  Activity,
  BarChart3,
  CircleDollarSign,
  Info,
  Lightbulb,
  Package,
  PieChart,
  ShieldCheck,
  ShoppingCart,
  Target,
  TrendingUp,
  Users,
} from "lucide-react";
import ModuleIntro from "../components/ModuleIntro";
import useApi from "../hooks/useApi";
import {
  ApiChart,
  ApiState,
  DateRangeFields,
  MetricValue,
} from "../components/ApiData";
import { formatCount, formatCurrency } from "../utils/format";

const EMPTY_VALUE = "Data Not Available";
const PRODUCT_SOURCES = ["products", "services"];
const SALES_SOURCES = ["products", "transactions", "transaction_items", "branches"];
const INPUT_CLASS =
  "w-full rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm text-[#52677F] disabled:bg-[#F7F9FC]";

function PageHeader({ language, title, description }) {
  return (
    <ModuleIntro
      language={language}
      eyebrow="PRODUCT INTELLIGENCE"
      title={title}
      description={description}
    />
  );
}

function DataUnavailable({ language, detail }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <div className="flex items-start gap-3 rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-4">
      <ShieldCheck size={19} className="mt-0.5 shrink-0 text-[#0868B2]" />
      <div>
        <p className="text-sm font-semibold text-[#011D3F]">{EMPTY_VALUE}</p>
        <p className="mt-1 text-xs leading-5 text-[#52677F]">
          {isID ? detail.id : detail.en}
        </p>
      </div>
    </div>
  );
}

function SourceNote({ language, sources, label }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <p className="text-xs leading-5 text-[#8290A1]">
      {label || (isID ? "Sumber data yang dibutuhkan:" : "Required data sources:")}{" "}
      <span className="font-medium text-[#52677F]">{sources.join(", ")}</span>
    </p>
  );
}

function ProductPage({ language, title, description, children, sources = SALES_SOURCES, sourceLabel, apiConnected = false }) {
  return (
    <div className="space-y-6">
      <PageHeader language={language} title={title} description={description} />
      {!apiConnected && <DataUnavailable
        language={language}
        detail={{
          id: "API backend dan schema DuckDB tidak tersedia untuk audit kolom maupun relasi produk, transaction_items, transaksi, dan branch. Tidak ada katalog atau hasil analisis contoh yang ditampilkan.",
          en: "The backend API and DuckDB schema are unavailable for auditing product, transaction_items, transaction, and branch columns or relationships. No sample catalogue or analysis findings are shown.",
        }}
      />}
      {children}
      <div className="rounded-lg border border-[#E3E8EF] bg-white p-4">
        <SourceNote language={language} sources={sources} label={sourceLabel} />
      </div>
    </div>
  );
}

function MetricGrid({ metrics, language }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {metrics.map(({ label, icon: Icon, id, en, value, loading, unavailable = false }) => (
        <article
          key={label}
          className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm"
        >
          <div className="flex items-start justify-between gap-3">
            <p className="text-xs font-semibold tracking-wider text-[#5A6B80]">
              {label}
            </p>
            <Icon size={19} className="shrink-0 text-[#0868B2]" />
          </div>
          <p className="mt-5 break-words text-lg font-semibold leading-6 text-[#011D3F]">
            <MetricValue value={value} loading={loading} unavailable={unavailable} />
          </p>
          <p className="mt-2 text-xs leading-5 text-[#8290A1]">
            {isID ? id : en}
          </p>
        </article>
      ))}
    </section>
  );
}

function ChartGrid({ panels, language, emptyMessage }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <section className="grid grid-cols-1 gap-5 xl:grid-cols-2">
      {panels.map(({ title, id, en, icon: Icon = BarChart3, data, categoryKey, series, type, valueFormatter }) => (
        <article
          key={title}
          className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm"
        >
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#EAF2FF] text-[#1455A0]">
              <Icon size={19} />
            </span>
            <div>
              <h2 className="font-semibold text-[#011D3F]">{title}</h2>
              <p className="mt-1 text-xs leading-5 text-[#8290A1]">
                {isID ? id : en}
              </p>
            </div>
          </div>
          <div className="mt-5">
            {series ? <ApiChart data={data} categoryKey={categoryKey} series={series} type={type} language={language} valueFormatter={valueFormatter} emptyMessage={emptyMessage} /> : (
              <div className="flex min-h-32 items-center justify-center rounded-lg border border-dashed border-[#DCE3EC] bg-[#FAFBFD] p-4 text-center">
                <p className="text-sm font-semibold text-[#8290A1]">{EMPTY_VALUE}</p>
              </div>
            )}
          </div>
        </article>
      ))}
    </section>
  );
}

function FilterPanel({ language, labels, dateRange = false }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2 xl:grid-cols-4">
      {dateRange && (
        <>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
              {isID ? "Tanggal mulai" : "Start date"}
            </span>
            <input type="date" disabled className={INPUT_CLASS} />
          </label>
          <label>
            <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
              {isID ? "Tanggal selesai" : "End date"}
            </span>
            <input type="date" disabled className={INPUT_CLASS} />
          </label>
        </>
      )}
      {labels.map((label) => (
        <label key={label}>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
            {label}
          </span>
          <select disabled value="" className={INPUT_CLASS}>
            <option value="">{EMPTY_VALUE}</option>
          </select>
        </label>
      ))}
    </section>
  );
}

function EmptyTable({ language, title, columns, searchLabel }) {
  const isID = language === "Bahasa Indonesia";
  return (
    <section className="space-y-4 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="font-semibold text-[#011D3F]">{title}</h2>
        <div className="flex w-full flex-wrap gap-3 sm:w-auto">
          {searchLabel && (
            <label className="w-full sm:w-56">
              <span className="sr-only">{searchLabel}</span>
              <input
                type="search"
                disabled
                placeholder={EMPTY_VALUE}
                className={INPUT_CLASS}
              />
            </label>
          )}
          <label className="w-full sm:w-48">
            <span className="sr-only">
              {isID ? "Urutkan" : "Sort"}
            </span>
            <select disabled value="" className={INPUT_CLASS}>
              <option value="">{isID ? "Urutkan — Data Not Available" : "Sort — Data Not Available"}</option>
            </select>
          </label>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[900px] text-left text-sm">
          <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
            <tr>
              {columns.map((column) => (
                <th key={column} className="px-4 py-3">{column}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <td
                colSpan={columns.length}
                className="px-4 py-10 text-center text-[#8290A1]"
              >
                {EMPTY_VALUE}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E3E8EF] pt-3">
        <p className="text-xs text-[#8290A1]">
          {isID ? "Jumlah record belum tersedia." : "Record count is unavailable."}
        </p>
        <div className="flex items-center gap-2">
          <button type="button" disabled className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs text-[#8290A1] disabled:opacity-50">
            {isID ? "Sebelumnya" : "Previous"}
          </button>
          <span className="text-xs text-[#8290A1]">{EMPTY_VALUE}</span>
          <button type="button" disabled className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs text-[#8290A1] disabled:opacity-50">
            {isID ? "Berikutnya" : "Next"}
          </button>
        </div>
      </div>
    </section>
  );
}

const metric = (label, icon, id, en) => ({ label, icon, id, en });

export function ProductOverview({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const params = { start_date: startDate, end_date: endDate };
  const overview = useApi("/api/product/overview", params);
  const performance = useApi("/api/product/performance", params);
  const affinity = useApi("/api/product/affinity", { ...params, limit: 10, offset: 0 });
  const branchPerformance = useApi("/api/product/branches", params);
  const products = performance.data || [];
  const branchRows = branchPerformance.data || [];
  const branchTotals = Object.values(
    branchRows.reduce((totals, row) => {
      const current = totals[row.branch_id] || {
        branch_name: row.branch_name,
        product_item_revenue: 0,
      };
      current.product_item_revenue += Number(row.product_item_revenue || 0);
      totals[row.branch_id] = current;
      return totals;
    }, {}),
  );
  const totalRevenue = products.reduce((sum, product) => sum + Number(product.product_item_revenue || 0), 0);
  const totalUnits = products.reduce((sum, product) => sum + Number(product.units_sold || 0), 0);
  const metrics = [
    { ...metric("TOTAL ACTIVE PRODUCTS", Package, "Jumlah produk aktif pada katalog.", "Number of active products in the catalogue."), value: formatCount(overview.data?.catalog_summary?.total_active_products), loading: overview.loading },
    { ...metric("PRODUCT ITEM REVENUE", CircleDollarSign, "Jumlah subtotal item produk pada transaksi completed; bukan final_amount.", "Sum of product item subtotals in completed transactions; not final_amount."), value: performance.loading ? undefined : formatCurrency(totalRevenue), loading: performance.loading },
    { ...metric("UNITS SOLD", ShoppingCart, "Jumlah quantity produk pada transaksi completed.", "Sum of product quantities in completed transactions."), value: performance.loading ? undefined : formatCount(totalUnits), loading: performance.loading },
  ];
  const panels = [
    { title: "Best Performing Products", id: "Ranking produk berdasarkan revenue item dari endpoint tervalidasi.", en: "Product ranking by item revenue from the validated endpoint.", icon: Target, data: products.slice(0, 10), categoryKey: "product_name", series: [{ key: "product_item_revenue", name: "Product item revenue", color: "#0868B2" }] },
    { title: "Product Affinity", id: "Pasangan produk pada transaksi completed; jumlah co-purchase bukan rekomendasi.", en: "Product pairs in completed transactions; co-purchase count is not a recommendation.", icon: ShoppingCart, data: affinity.data?.items, categoryKey: "product_name_a", series: [{ key: "co_purchase_transactions", name: "Co-purchase transactions", color: "#16805D" }] },
    { title: "Product Performance by Branch", id: "Subtotal produk dijumlahkan dari baris produk untuk setiap branch transaksi.", en: "Product subtotals are aggregated from product lines for each transaction branch.", icon: Users, data: branchTotals, categoryKey: "branch_name", series: [{ key: "product_item_revenue", name: "Product item revenue", color: "#7A5AF8" }] },
  ];
  return (
    <ProductPage
      language={language}
      title="Executive Overview"
      description={{
        id: "Ringkasan katalog, revenue produk, unit terjual, produk unggulan, affinity, dan performa berdasarkan branch.",
        en: "Summary of catalogue, product revenue, units sold, leading products, affinity, and branch performance.",
      }}
      apiConnected
    >
      <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2">
        <DateRangeFields language={language} startDate={startDate} endDate={endDate} onStartDate={setStartDate} onEndDate={setEndDate} />
      </section>
      <MetricGrid metrics={metrics} language={language} />
      <ApiState loading={overview.loading || performance.loading || affinity.loading || branchPerformance.loading} error={overview.error || performance.error || affinity.error || branchPerformance.error} retry={() => { overview.retry(); performance.retry(); affinity.retry(); branchPerformance.retry(); }} language={language} />
      <ChartGrid panels={panels} language={language} />
      <p className="text-xs leading-5 text-[#8290A1]">
        {isID
          ? "Revenue produk harus memakai nilai item yang terverifikasi dan bukan profit. Unit terjual adalah jumlah quantity; jumlah transaksi produk dihitung sebagai transaksi unik."
          : "Product revenue must use a verified item amount and is not profit. Units sold are the sum of quantity; product transaction count uses unique transactions."}
      </p>
    </ProductPage>
  );
}

export function ProductPerformance({ language = "English" }) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const params = { start_date: startDate, end_date: endDate };
  const performance = useApi("/api/product/performance", params);
  const trend = useApi("/api/product/trend", params);
  const branches = useApi("/api/product/branches", params);
  const products = performance.data || [];
  const branchTotals = Object.values(
    (branches.data || []).reduce((totals, row) => {
      const current = totals[row.branch_id] || {
        branch_name: row.branch_name,
        product_item_revenue: 0,
      };
      current.product_item_revenue += Number(row.product_item_revenue || 0);
      totals[row.branch_id] = current;
      return totals;
    }, {}),
  );
  const totalRevenue = products.reduce((sum, product) => sum + Number(product.product_item_revenue || 0), 0);
  const totalUnits = products.reduce((sum, product) => sum + Number(product.units_sold || 0), 0);
  const metrics = [
    { ...metric("TOTAL PRODUCT UNITS SOLD", ShoppingCart, "Jumlah quantity item produk.", "Sum of product item quantities."), value: performance.loading ? undefined : formatCount(totalUnits), loading: performance.loading },
    { ...metric("PRODUCT ITEM REVENUE", CircleDollarSign, "Subtotal item produk; bukan revenue transaksi final.", "Product item subtotal; not final transaction revenue."), value: performance.loading ? undefined : formatCurrency(totalRevenue), loading: performance.loading },
    { ...metric("PRODUCTS WITH SALES", Package, "Jumlah produk dengan baris penjualan pada periode.", "Products with sales rows in the selected period."), value: performance.loading ? undefined : formatCount(products.length), loading: performance.loading },
  ];
  const panels = [
    { title: "Best Performing Products", id: "Ranking berdasarkan product_item_revenue dari transaksi completed.", en: "Ranked by product_item_revenue from completed transactions.", icon: Target, data: products.slice(0, 10), categoryKey: "product_name", series: [{ key: "product_item_revenue", name: "Product item revenue", color: "#0868B2" }] },
    { title: "Lowest Performing Products", id: "Produk dengan subtotal penjualan terendah pada hasil transaksi yang tersedia.", en: "Products with the lowest item subtotal in the available transaction results.", icon: Activity, data: products.slice(-10).reverse(), categoryKey: "product_name", series: [{ key: "product_item_revenue", name: "Product item revenue", color: "#D97706" }] },
    { title: "Product Sales Trend", id: "Tren unit terjual dan nilai penjualan dari waktu ke waktu.", en: "Units sold and sales value over time.", icon: TrendingUp, data: trend.data, categoryKey: "transaction_month", series: [{ key: "product_item_revenue", name: "Product item revenue", color: "#0868B2" }], type: "line" },
    { title: "Product Performance by Branch", id: "Subtotal produk dijumlahkan dari baris item untuk setiap branch.", en: "Product subtotals are aggregated from item lines for each branch.", icon: Users, data: branchTotals, categoryKey: "branch_name", series: [{ key: "product_item_revenue", name: "Product item revenue", color: "#7A5AF8" }] },
  ];
  return (
    <ProductPage
      language={language}
      title="Product Performance"
      description={{
        id: "Evaluasi volume unit, nilai penjualan, transaksi unik, dan performa produk berdasarkan branch.",
        en: "Evaluate units, sales value, unique transactions, and product performance by branch.",
      }}
      apiConnected
    >
      <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2">
        <DateRangeFields language={language} startDate={startDate} endDate={endDate} onStartDate={setStartDate} onEndDate={setEndDate} />
      </section>
      <MetricGrid metrics={metrics} language={language} />
      <ApiState loading={performance.loading || trend.loading || branches.loading} error={performance.error || trend.error || branches.error} empty={!performance.loading && !performance.error && !products.length} retry={() => { performance.retry(); trend.retry(); branches.retry(); }} language={language} />
      <ChartGrid panels={panels} language={language} />
      <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="mb-4"><h2 className="font-semibold text-[#011D3F]">Product Performance Detail</h2><p className="mt-1 text-xs text-[#8290A1]">Product item revenue is subtotal, not final_amount; services are excluded.</p></div>
        <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-sm"><thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]"><tr>{["Product ID", "Product Name", "Category", "Units Sold", "Product Item Revenue", "Purchasing Transactions", "Active"].map((item) => <th key={item} className="px-4 py-3">{item}</th>)}</tr></thead><tbody>{products.length ? products.map((row) => <tr key={row.product_id} className="border-t border-[#E3E8EF]"><td className="px-4 py-3">{row.product_id}</td><td className="px-4 py-3">{row.product_name}</td><td className="px-4 py-3">{row.category ?? EMPTY_VALUE}</td><td className="px-4 py-3">{formatCount(row.units_sold)}</td><td className="px-4 py-3">{formatCurrency(row.product_item_revenue)}</td><td className="px-4 py-3">{formatCount(row.purchasing_transactions)}</td><td className="px-4 py-3">{row.is_active ? "Yes" : "No"}</td></tr>) : !performance.loading && <tr><td colSpan={7} className="px-4 py-10 text-center text-[#8290A1]">{EMPTY_VALUE}</td></tr>}</tbody></table></div>
      </section>
      <p className="text-xs leading-5 text-[#8290A1]">
        {language === "Bahasa Indonesia"
          ? "Unit sold dihitung dari quantity item; transaction count adalah jumlah transaksi unik. Revenue tidak boleh dijumlahkan berulang setelah JOIN."
          : "Units sold come from item quantity; transaction count is the number of unique transactions. Revenue must not be duplicated after joins."}
      </p>
    </ProductPage>
  );
}

export function ProductPortfolio({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [itemType, setItemType] = useState("");
  const [active, setActive] = useState("");
  const [sortBy, setSortBy] = useState("item_revenue");
  const [sortOrder, setSortOrder] = useState("desc");
  const [offset, setOffset] = useState(0);
  const limit = 20;
  const catalog = useApi("/api/product/catalog", {
    search,
    category,
    item_type: itemType,
    active,
    sort_by: sortBy,
    sort_order: sortOrder,
    limit,
    offset,
  });
  const rows = catalog.data?.items || [];
  const total = catalog.data?.total || 0;
  const changeFilter = (setter) => (event) => {
    setter(event.target.value);
    setOffset(0);
  };
  return (
    <ProductPage
      language={language}
      title="Product Portfolio"
      description={{
        id: "Tinjau katalog products dan services bersama performa historis yang tersedia.",
        en: "Review the products and services catalogue alongside available historical performance.",
      }}
      sources={PRODUCT_SOURCES}
      apiConnected
    >
      <ApiState
        loading={catalog.loading}
        error={catalog.error}
        retry={catalog.retry}
        language={language}
      />
      <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2 xl:grid-cols-3">
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Cari produk atau layanan" : "Search products or services"}</span>
          <input value={search} onChange={changeFilter(setSearch)} className={INPUT_CLASS} type="search" />
        </label>
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Kategori" : "Category"}</span>
          <select value={category} onChange={changeFilter(setCategory)} className={INPUT_CLASS}>
            <option value="">{isID ? "Semua kategori" : "All categories"}</option>
            {(catalog.data?.filter_options?.categories || []).map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Jenis item" : "Item type"}</span>
          <select value={itemType} onChange={changeFilter(setItemType)} className={INPUT_CLASS}>
            <option value="">{isID ? "Semua jenis" : "All types"}</option>
            <option value="PRODUCT">Product</option>
            <option value="SERVICE">Service</option>
          </select>
        </label>
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Status katalog" : "Catalog status"}</span>
          <select value={active} onChange={changeFilter(setActive)} className={INPUT_CLASS}>
            <option value="">{isID ? "Semua status" : "All statuses"}</option>
            <option value="true">{isID ? "Aktif" : "Active"}</option>
            <option value="false">{isID ? "Tidak aktif" : "Inactive"}</option>
          </select>
        </label>
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Urutkan berdasarkan" : "Sort by"}</span>
          <select value={sortBy} onChange={changeFilter(setSortBy)} className={INPUT_CLASS}>
            <option value="item_revenue">{isID ? "Pendapatan item" : "Item revenue"}</option>
            <option value="units_sold">{isID ? "Unit terjual" : "Units sold"}</option>
            <option value="transaction_count">{isID ? "Jumlah transaksi" : "Transaction count"}</option>
            <option value="item_name">{isID ? "Nama item" : "Item name"}</option>
            <option value="price">{isID ? "Harga" : "Price"}</option>
          </select>
        </label>
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">{isID ? "Arah urutan" : "Sort order"}</span>
          <select value={sortOrder} onChange={changeFilter(setSortOrder)} className={INPUT_CLASS}>
            <option value="desc">{isID ? "Menurun" : "Descending"}</option>
            <option value="asc">{isID ? "Menaik" : "Ascending"}</option>
          </select>
        </label>
      </section>
      <section className="space-y-4 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-semibold text-[#011D3F]">Product & Service Catalogue</h2>
          <p className="text-xs text-[#8290A1]">{formatCount(total)} {isID ? "item" : "items"}</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
              <tr>{["ID", "Name", "Type", "Category", "Price", "Status", "Units Sold", "Item Revenue", "Transactions"].map((item) => <th key={item} className="px-4 py-3">{item}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={`${row.item_type}-${row.item_id}`} className="border-t border-[#E3E8EF]">
                  <td className="px-4 py-3">{row.item_id}</td>
                  <td className="px-4 py-3 font-medium">{row.item_name}</td>
                  <td className="px-4 py-3">{row.item_type}</td>
                  <td className="px-4 py-3">{row.category ?? EMPTY_VALUE}</td>
                  <td className="px-4 py-3">{formatCurrency(row.price)}</td>
                  <td className="px-4 py-3">{row.is_active ? (isID ? "Aktif" : "Active") : (isID ? "Tidak aktif" : "Inactive")}</td>
                  <td className="px-4 py-3">{formatCount(row.units_sold)}</td>
                  <td className="px-4 py-3">{formatCurrency(row.item_revenue)}</td>
                  <td className="px-4 py-3">{formatCount(row.transaction_count)}</td>
                </tr>
              ))}
              {!rows.length && !catalog.loading && <tr><td colSpan={9} className="px-4 py-10 text-center text-[#8290A1]">{isID ? "Tidak ada item katalog untuk filter ini." : "No catalogue items match these filters."}</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-between border-t border-[#E3E8EF] pt-3">
          <span className="text-xs text-[#8290A1]">{isID ? "Menampilkan" : "Showing"} {Math.min(offset + 1, total)}–{Math.min(offset + rows.length, total)} {isID ? "dari" : "of"} {total}</span>
          <div className="flex gap-2">
            <button type="button" disabled={offset === 0 || catalog.loading} onClick={() => setOffset((value) => Math.max(0, value - limit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">{isID ? "Sebelumnya" : "Previous"}</button>
            <button type="button" disabled={offset + rows.length >= total || catalog.loading} onClick={() => setOffset((value) => value + limit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">{isID ? "Berikutnya" : "Next"}</button>
          </div>
        </div>
      </section>
      <p className="text-xs leading-5 text-[#8290A1]">
        {language === "Bahasa Indonesia"
          ? "Katalog bersifat hanya-baca. Revenue adalah subtotal item produk/layanan pada transaksi completed, bukan profit atau final_amount."
          : "The catalogue is read-only. Revenue is the product/service item subtotal on completed transactions, not profit or final_amount."}
      </p>
    </ProductPage>
  );
}

export function ProductAnalysis({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [search, setSearch] = useState("");
  const [activeFilter, setActiveFilter] = useState("");
  const params = {
    start_date: startDate,
    end_date: endDate,
    search: search.trim(),
    active: activeFilter === "" ? "" : activeFilter === "true",
  };
  const categories = useApi("/api/product/categories", params);
  const trend = useApi("/api/product/trend", params);
  const performance = useApi("/api/product/performance", params);
  const branches = useApi("/api/product/branches", params);
  const portfolio = useApi("/api/product/catalog", {
    ...params,
    item_type: "PRODUCT",
    sort_by: "item_revenue",
    sort_order: "desc",
    limit: 500,
    offset: 0,
  });
  const categoryRows = categories.data || [];
  const productRows = performance.data || [];
  const portfolioRows = portfolio.data?.items || [];
  const categoryRevenueDistribution = useMemo(() => {
    const totalRevenue = categoryRows.reduce(
      (total, row) => total + Number(row.product_item_revenue || 0),
      0,
    );
    return categoryRows.map((row) => ({
      ...row,
      revenue_share_pct: totalRevenue
        ? (Number(row.product_item_revenue || 0) * 100) / totalRevenue
        : 0,
    }));
  }, [categoryRows]);
  const portfolioStatusRows = useMemo(() => {
    const statusTotals = new Map([
      [true, { status: isID ? "Aktif" : "Active", product_count: 0, item_revenue: 0 }],
      [false, { status: isID ? "Tidak aktif" : "Inactive", product_count: 0, item_revenue: 0 }],
    ]);
    for (const product of portfolioRows) {
      const current = statusTotals.get(Boolean(product.is_active));
      current.product_count += 1;
      current.item_revenue += Number(product.item_revenue || 0);
    }
    return portfolioRows.length ? [...statusTotals.values()] : [];
  }, [portfolioRows, isID]);
  const branchTotals = Object.values(
    (branches.data || []).reduce((totals, row) => {
      const current = totals[row.branch_id] || {
        branch_name: row.branch_name,
        product_item_revenue: 0,
      };
      current.product_item_revenue += Number(row.product_item_revenue || 0);
      totals[row.branch_id] = current;
      return totals;
    }, {}),
  );
  const panels = [
    { title: "Product Revenue Contribution", id: "Subtotal produk per kategori; bukan profit.", en: "Product subtotal by category; not profit.", icon: CircleDollarSign, data: categoryRows, categoryKey: "category", series: [{ key: "product_item_revenue", name: isID ? "Revenue item produk" : "Product item revenue", color: "#0868B2" }], valueFormatter: (value) => formatCurrency(Number(value), language) },
    { title: "Product Sales Trend", id: "Tren subtotal revenue item produk dari transaksi completed.", en: "Product item-subtotal revenue trend from completed transactions.", icon: TrendingUp, data: trend.data, categoryKey: "transaction_month", series: [{ key: "product_item_revenue", name: isID ? "Revenue item produk" : "Product item revenue", color: "#0868B2" }], type: "line", valueFormatter: (value) => formatCurrency(Number(value), language) },
    { title: "Product Purchase Frequency", id: "Jumlah transaksi unik dengan setiap produk.", en: "Unique transactions containing each product.", icon: Activity, data: productRows.slice(0, 10), categoryKey: "product_name", series: [{ key: "purchasing_transactions", name: isID ? "Transaksi pembelian" : "Purchasing transactions", color: "#16805D" }], valueFormatter: (value) => formatCount(Number(value), language) },
    { title: "Product Performance Comparison", id: "Perbandingan subtotal item aktual per produk.", en: "Comparison of observed item subtotals by product.", icon: BarChart3, data: productRows.slice(0, 10), categoryKey: "product_name", series: [{ key: "product_item_revenue", name: isID ? "Revenue item produk" : "Product item revenue", color: "#0868B2" }], valueFormatter: (value) => formatCurrency(Number(value), language) },
    { title: "Product Portfolio Status", id: "Jumlah produk aktif dan tidak aktif dalam katalog.", en: "Count of active and inactive products in the catalogue.", icon: Package, data: portfolioStatusRows, categoryKey: "status", series: [{ key: "product_count", name: isID ? "Jumlah produk" : "Product count", color: "#16805D" }], valueFormatter: (value) => formatCount(Number(value), language) },
    { title: "Product Performance by Branch", id: "Subtotal produk dijumlahkan untuk setiap branch transaksi.", en: "Product subtotals are aggregated for each transaction branch.", icon: Users, data: branchTotals, categoryKey: "branch_name", series: [{ key: "product_item_revenue", name: isID ? "Revenue item produk" : "Product item revenue", color: "#7A5AF8" }], valueFormatter: (value) => formatCurrency(Number(value), language) },
    { title: "Product Revenue Distribution", id: "Persentase subtotal revenue produk pada setiap kategori.", en: "Product revenue-subtotal share for each category.", icon: PieChart, data: categoryRevenueDistribution, categoryKey: "category", series: [{ key: "revenue_share_pct", name: isID ? "Kontribusi revenue" : "Revenue share", color: "#B7791F" }], valueFormatter: (value) => `${Number(value).toFixed(1)}%` },
  ];
  return (
    <ProductPage
      language={language}
      title="Product Analysis"
      description={{
        id: "Analisis tren, kontribusi revenue, frekuensi pembelian, dan performa portofolio produk.",
        en: "Analyze trends, revenue contribution, purchase frequency, and product portfolio performance.",
      }}
      sourceLabel={isID ? "Sumber data aktual:" : "Actual data sources:"}
      apiConnected
    >
      <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2">
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
            {isID ? "Cari nama produk" : "Search product name"}
          </span>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={isID ? "Contoh: Bundle Sequi" : "Example: Bundle Sequi"}
            className={INPUT_CLASS}
          />
        </label>
        <label>
          <span className="mb-1.5 block text-xs font-semibold text-[#5A6B80]">
            {isID ? "Status produk" : "Product status"}
          </span>
          <select
            value={activeFilter}
            onChange={(event) => setActiveFilter(event.target.value)}
            className={INPUT_CLASS}
          >
            <option value="">{isID ? "Semua status" : "All statuses"}</option>
            <option value="true">{isID ? "Aktif" : "Active"}</option>
            <option value="false">{isID ? "Tidak aktif" : "Inactive"}</option>
          </select>
        </label>
        <p className="text-xs leading-5 text-[#8290A1] sm:col-span-2">
          {isID
            ? "Pencarian nama dan status akan memfilter seluruh grafik produk di bawah."
            : "The name search and status filter apply to all product charts below."}
        </p>
      </section>
      <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2">
        <DateRangeFields language={language} startDate={startDate} endDate={endDate} onStartDate={setStartDate} onEndDate={setEndDate} />
      </section>
      <ApiState
        loading={categories.loading || trend.loading || performance.loading || branches.loading || portfolio.loading}
        error={categories.error || trend.error || performance.error || branches.error || portfolio.error}
        retry={() => { categories.retry(); trend.retry(); performance.retry(); branches.retry(); portfolio.retry(); }}
        language={language}
      />
      <ChartGrid
        panels={panels}
        language={language}
        emptyMessage={
          isID
            ? "Tidak ada produk yang cocok dengan filter ini."
            : "No products match these filters."
        }
      />
      <div className="rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-4 text-sm leading-6 text-[#52677F]">
        {isID
          ? "Pertumbuhan, margin/profit, customer preference, dan rekomendasi tidak disimpulkan dari satu periode transaksi. Membership per transaksi membutuhkan aturan temporal yang disetujui."
          : "Growth, margin/profit, customer preference, and recommendations are not inferred from a single transaction period. Membership per transaction requires an approved temporal rule."}
      </div>
      <p className="text-xs leading-5 text-[#8290A1]">
        {isID
          ? "Revenue produk bukan profit. Analisis pertumbuhan memerlukan periode pembanding dan definisi metrik yang konsisten."
          : "Product revenue is not profit. Growth analysis requires a comparison period and a consistent metric definition."}
      </p>
    </ProductPage>
  );
}

export function ProductAffinity({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 20;
  const affinity = useApi("/api/product/affinity", {
    start_date: startDate,
    end_date: endDate,
    limit,
    offset,
  });
  const pairs = affinity.data?.items || [];
  const pairRows = pairs.map((row) => ({
    ...row,
    pair_name: `${row.product_name_a} + ${row.product_name_b}`,
  }));
  const matrixProducts = useMemo(() => {
    const counts = new Map();
    for (const pair of pairs) {
      counts.set(
        pair.product_id_a,
        (counts.get(pair.product_id_a) || 0) + pair.co_purchase_transactions,
      );
      counts.set(
        pair.product_id_b,
        (counts.get(pair.product_id_b) || 0) + pair.co_purchase_transactions,
      );
    }
    return [...counts.entries()]
      .sort((left, right) => right[1] - left[1] || left[0].localeCompare(right[0]))
      .slice(0, 10)
      .map(([productId]) => {
        const pair = pairs.find(
          (item) => item.product_id_a === productId || item.product_id_b === productId,
        );
        return {
          product_id: productId,
          product_name:
            pair.product_id_a === productId
              ? pair.product_name_a
              : pair.product_name_b,
        };
      });
  }, [pairs]);
  const matrixValues = useMemo(
    () =>
      new Map(
        pairs.map((pair) => [
          `${pair.product_id_a}:${pair.product_id_b}`,
          pair,
        ]),
      ),
    [pairs],
  );
  const hasAboveBaselinePairs = pairs.some((pair) => Number(pair.lift) > 1);
  const panels = [
    { title: "Frequently Purchased Together", id: "Pasangan produk berdasarkan jumlah transaksi completed yang memuat keduanya.", en: "Product pairs by completed transactions containing both items.", icon: ShoppingCart, data: pairRows, categoryKey: "pair_name", series: [{ key: "co_purchase_transactions", name: isID ? "Transaksi pembelian bersama" : "Co-purchase transactions", color: "#0868B2" }], valueFormatter: (value) => formatCount(Number(value), language) },
  ];
  return (
    <ProductPage
      language={language}
      title="Product Affinity"
      description={{
        id: "Analisis asosiasi pembelian antarproduk berdasarkan transactions dan transaction_items.",
        en: "Analyze product purchase associations using transactions and transaction_items.",
      }}
      apiConnected
    >
      <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2">
        <DateRangeFields language={language} startDate={startDate} endDate={endDate} onStartDate={(value) => { setStartDate(value); setOffset(0); }} onEndDate={(value) => { setEndDate(value); setOffset(0); }} />
      </section>
      <ApiState
        loading={affinity.loading}
        error={affinity.error}
        empty={!affinity.loading && !affinity.error && pairs.length === 0}
        retry={affinity.retry}
        language={language}
      />
      <ChartGrid
        panels={panels}
        language={language}
        emptyMessage={
          isID
            ? "Tidak ada pasangan produk untuk periode ini."
            : "No product pairs match this period."
        }
      />
      <div className="flex items-start gap-3 rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-4">
        <Info size={19} className="mt-0.5 shrink-0 text-[#0868B2]" />
        <div className="text-sm leading-6 text-[#52677F]">
          <p>
            {isID
              ? "Support = proporsi transaksi completed berisi minimal satu produk yang memuat pasangan. Confidence A→B = proporsi transaksi A yang juga memuat B; lift membandingkan frekuensi pasangan aktual dengan frekuensi jika independen."
              : "Support is the share of completed product baskets containing a pair. Confidence A→B is the share of A baskets that also contain B; lift compares observed pair frequency with the expected frequency under independence."}
          </p>
          <p className="mt-1">
            {isID
              ? "Metrik ini adalah asosiasi observasional, bukan sebab-akibat atau eligibility. Tidak ada rekomendasi per pelanggan yang dibuat."
              : "These are observational associations, not causality or eligibility. No customer-level recommendation is generated."}
          </p>
        </div>
      </div>
      <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="mb-4">
          <h2 className="font-semibold text-[#011D3F]">
            {isID ? "Metrik pasangan produk teratas" : "Top product-pair measures"}
          </h2>
          <p className="mt-1 text-xs text-[#8290A1]">
            {isID
              ? "Urut berdasarkan transaksi completed yang memuat kedua produk."
              : "Ranked by Completed transactions containing both products."}
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1050px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
              <tr>
                {[
                  isID ? "Produk A" : "Product A",
                  isID ? "Produk B" : "Product B",
                  isID ? "Transaksi bersama" : "Co-purchase transactions",
                  "Support",
                  "Confidence A→B",
                  "Confidence B→A",
                  "Lift",
                ].map((item) => <th key={item} className="px-4 py-3">{item}</th>)}
              </tr>
            </thead>
            <tbody>
              {pairs.map((row) => (
                <tr key={`${row.product_id_a}-${row.product_id_b}`} className="border-t border-[#E3E8EF]">
                  <td className="px-4 py-3">{row.product_name_a}</td>
                  <td className="px-4 py-3">{row.product_name_b}</td>
                  <td className="px-4 py-3">{formatCount(row.co_purchase_transactions, language)}</td>
                  <td className="px-4 py-3">{Number(row.support).toFixed(4)}</td>
                  <td className="px-4 py-3">{Number(row.confidence_a_to_b).toFixed(4)}</td>
                  <td className="px-4 py-3">{Number(row.confidence_b_to_a).toFixed(4)}</td>
                  <td className="px-4 py-3">{Number(row.lift).toFixed(4)}</td>
                </tr>
              ))}
              {!pairs.length && !affinity.loading && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-[#8290A1]">
                    {isID ? "Tidak ada pasangan untuk filter ini." : "No pairs match this filter."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex justify-end gap-2 border-t border-[#E3E8EF] pt-3">
          <button type="button" disabled={offset === 0 || affinity.loading} onClick={() => setOffset((current) => Math.max(0, current - limit))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">{isID ? "Sebelumnya" : "Previous"}</button>
          <button type="button" disabled={pairs.length < limit || affinity.loading} onClick={() => setOffset((current) => current + limit)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-xs disabled:opacity-40">{isID ? "Berikutnya" : "Next"}</button>
        </div>
      </section>
      <section className="space-y-4 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div>
          <h2 className="font-semibold text-[#011D3F]">
            {isID ? "Matriks affinity pasangan teratas" : "Top-pair affinity matrix"}
          </h2>
          <p className="mt-1 text-xs leading-5 text-[#8290A1]">
            {isID
              ? "Sel menampilkan lift yang terhitung untuk pasangan pada hasil teratas. Tanda — berarti pasangan tidak termasuk hasil halaman ini, bukan bukti tidak pernah dibeli bersama."
              : "Cells show lift for pairs returned on this page. A dash means the pair is not in this page's results, not proof it was never co-purchased."}
          </p>
        </div>
        <div className="overflow-auto">
          {matrixProducts.length ? (
            <table className="w-full min-w-[760px] text-center text-xs">
              <thead className="bg-[#F7F9FC] text-[#5A6B80]">
                <tr>
                  <th className="sticky left-0 bg-[#F7F9FC] px-3 py-2 text-left">
                    {isID ? "Produk" : "Product"}
                  </th>
                  {matrixProducts.map((product) => (
                    <th key={product.product_id} className="min-w-24 px-3 py-2">
                      {product.product_name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {matrixProducts.map((rowProduct) => (
                  <tr key={rowProduct.product_id} className="border-t border-[#E3E8EF]">
                    <th className="sticky left-0 bg-white px-3 py-2 text-left font-medium text-[#52677F]">
                      {rowProduct.product_name}
                    </th>
                    {matrixProducts.map((columnProduct) => {
                      const [productIdA, productIdB] = [
                        rowProduct.product_id,
                        columnProduct.product_id,
                      ].sort();
                      const pair = matrixValues.get(`${productIdA}:${productIdB}`);
                      const isDiagonal = rowProduct.product_id === columnProduct.product_id;
                      return (
                        <td
                          key={columnProduct.product_id}
                          title={
                            pair
                              ? `${formatCount(pair.co_purchase_transactions, language)} ${
                                  isID ? "transaksi bersama" : "co-purchase transactions"
                                }`
                              : undefined
                          }
                          className={`px-3 py-2 ${pair && !isDiagonal ? "bg-[#EAF2FF] font-semibold text-[#1455A0]" : "text-[#8290A1]"}`}
                        >
                          {isDiagonal ? "—" : pair ? Number(pair.lift).toFixed(2) : "—"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="py-6 text-center text-sm text-[#8290A1]">
              {isID ? "Matriks akan muncul saat pasangan tersedia." : "The matrix appears when product pairs are available."}
            </p>
          )}
        </div>
      </section>
      <section className="space-y-4 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div>
          <h2 className="font-semibold text-[#011D3F]">
            {isID ? "Analisis kombinasi produk" : "Product combination analysis"}
          </h2>
          <p className="mt-1 text-xs text-[#8290A1]">
            {isID
              ? "Jumlah pelanggan dan transaksi yang memuat pasangan produk."
              : "Customer and transaction counts for each product pair."}
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs text-[#5A6B80]">
              <tr>
                {[isID ? "Pasangan produk" : "Product pair", isID ? "Pelanggan bersama" : "Co-purchase customers", isID ? "Transaksi bersama" : "Co-purchase transactions", "Support"].map((item) => <th key={item} className="px-3 py-2">{item}</th>)}
              </tr>
            </thead>
            <tbody>
              {pairs.map((row) => (
                <tr key={`${row.product_id_a}-${row.product_id_b}`} className="border-t border-[#E3E8EF]">
                  <td className="px-3 py-2">{row.product_name_a} + {row.product_name_b}</td>
                  <td className="px-3 py-2">{formatCount(row.co_purchase_customers, language)}</td>
                  <td className="px-3 py-2">{formatCount(row.co_purchase_transactions, language)}</td>
                  <td className="px-3 py-2">{Number(row.support).toFixed(4)}</td>
                </tr>
              ))}
              {!pairs.length && !affinity.loading && (
                <tr><td colSpan={4} className="px-3 py-8 text-center text-[#8290A1]">{isID ? "Tidak ada kombinasi untuk filter ini." : "No combinations match this filter."}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <section className="space-y-4 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div>
          <h2 className="font-semibold text-[#011D3F]">
            {isID ? "Kandidat cross-sell untuk tinjauan manual" : "Cross-sell candidates for manual review"}
          </h2>
          <p className="mt-1 text-xs leading-5 text-[#8290A1]">
            {isID
              ? hasAboveBaselinePairs
                ? "Pasangan diurutkan berdasarkan transaksi bersama. Confidence mengukur kemunculan dalam basket yang sama, bukan urutan pembelian. Asosiasi ini bukan eligibility pelanggan atau rekomendasi otomatis."
                : "Belum ada pasangan pada hasil ini dengan lift > 1. Tabel tetap menampilkan pasangan dengan transaksi bersama terbanyak sebagai bahan tinjauan, bukan peluang cross-sell yang terkonfirmasi."
              : hasAboveBaselinePairs
                ? "Pairs are ranked by co-purchase transactions. Confidence measures co-occurrence in the same basket, not purchase sequence. These associations are not customer eligibility or automated recommendations."
                : "No pair in these results has lift > 1. The table still shows the most frequently co-purchased pairs for review, not confirmed cross-sell opportunities."}
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[850px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs text-[#5A6B80]">
              <tr>
                {[
                  isID ? "Produk A" : "Product A",
                  isID ? "Produk B (dibeli bersama)" : "Product B (co-purchased)",
                  isID ? "Transaksi bersama" : "Co-purchase transactions",
                  "Confidence A→B",
                  "Confidence B→A",
                  "Lift",
                  isID ? "Eligibility" : "Eligibility",
                  isID ? "Tindakan" : "Action",
                ].map((item) => <th key={item} className="px-3 py-2">{item}</th>)}
              </tr>
            </thead>
            <tbody>
              {pairs.map((pair) => (
                <tr key={`${pair.product_id_a}-${pair.product_id_b}`} className="border-t border-[#E3E8EF]">
                  <td className="px-3 py-2">{pair.product_name_a}</td>
                  <td className="px-3 py-2">{pair.product_name_b}</td>
                  <td className="px-3 py-2">{formatCount(pair.co_purchase_transactions)}</td>
                  <td className="px-3 py-2">{Number(pair.confidence_a_to_b).toFixed(4)}</td>
                  <td className="px-3 py-2">{Number(pair.confidence_b_to_a).toFixed(4)}</td>
                  <td className="px-3 py-2">{Number(pair.lift).toFixed(4)}</td>
                  <td className="px-3 py-2">{isID ? "Belum tervalidasi" : "Not validated"}</td>
                  <td className="px-3 py-2">{isID ? "Tinjau manual" : "Review manually"}</td>
                </tr>
              ))}
              {!pairs.length && !affinity.loading && (
                <tr><td colSpan={8} className="px-3 py-8 text-center text-[#8290A1]">{isID ? "Tidak ada pasangan untuk ditinjau pada filter ini." : "No pairs to review for this filter."}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </ProductPage>
  );
}

export function ProductEligibility({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const req = useApi("/api/product/eligibility/rules");
  const data = req.data;
  const T = (id, en) => (isID ? id : en);
  return (
    <div className="space-y-5">
      <ModuleIntro
        language={language}
        eyebrow="PRODUCT · ELIGIBILITY"
        title={T("Eligibility Produk", "Product Eligibility")}
        description={{
          id: "Aturan yang menentukan item mana yang boleh direkomendasikan dan ditawarkan. Tim Product mengendalikannya lewat status aktif dan stok di Product Catalog.",
          en: "The rule that decides which items may be recommended and offered. Product controls it through active status and stock in the Product Catalog.",
        }}
      />
      {req.loading && <p className="text-sm text-[#52677F]">{T("Memuat…", "Loading…")}</p>}
      {req.error && <p className="text-sm text-[#B42318]">{req.error}</p>}
      {data && (
        <>
          <section className="grid gap-4 md:grid-cols-4">
            {[
              [T("Item di katalog", "Catalogue items"), formatCount(data.items)],
              [T("Boleh ditawarkan", "Offerable"), formatCount(data.offerable_items)],
              [T("Dinonaktifkan / habis", "Inactive / out of stock"), formatCount(data.items - data.offerable_items)],
              [T("Pelanggan punya ≥1 item layak", "Customers with ≥1 eligible item"),
                `${formatCount(data.customers_with_offerable_item)} / ${formatCount(data.customers_with_purchases)}`],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
                <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</p>
                <p className="mt-2 text-2xl font-semibold text-[#011D3F]">{value}</p>
              </div>
            ))}
          </section>

          <section className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-[#C7D8E8] bg-white p-5 shadow-sm">
              <h2 className="font-semibold text-[#011D3F]">{T("Aturan yang berlaku", "Rule in force")} <span className="ml-1 text-xs font-medium text-[#8290A1]">{data.rule.version}</span></h2>
              <p className="mt-1 text-sm text-[#52677F]">{T("Sebuah item layak untuk seorang pelanggan bila semua syarat ini terpenuhi:", "An item is eligible for a customer when all of these hold:")}</p>
              <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-[#172033]">
                {data.rule.conditions.map((c) => <li key={c}>{c}</li>)}
              </ol>
            </div>
            <div className="rounded-xl border border-[#C7D8E8] bg-white p-5 shadow-sm">
              <h2 className="font-semibold text-[#011D3F]">{T("Dipakai di mana", "Where it is used")}</h2>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-[#172033]">
                {data.rule.used_in.map((c) => <li key={c}>{c}</li>)}
              </ul>
              <p className="mt-3 rounded-lg bg-[#EDF4FA] p-3 text-sm text-[#284A6B]">
                {T("Untuk mengubah hasilnya, buka Product Catalog: nonaktifkan item atau catat stok habis. Perubahan langsung berlaku di Customer 360 dan di pilihan penawaran Marketing, dan tercatat di audit.",
                  "To change the outcome, open the Product Catalog: deactivate an item or record it out of stock. It applies at once in Customer 360 and in Marketing's offer list, and is audited.")}
              </p>
            </div>
          </section>

          <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
            <h2 className="font-semibold text-[#011D3F]">{T("Jangkauan per kategori", "Reach per category")}</h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[720px] text-left text-sm">
                <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                  <tr>
                    <th className="px-3 py-2">{T("Kategori", "Category")}</th>
                    <th className="px-3 py-2">{T("Jenis", "Type")}</th>
                    <th className="px-3 py-2">{T("Item", "Items")}</th>
                    <th className="px-3 py-2">{T("Boleh ditawarkan", "Offerable")}</th>
                    <th className="px-3 py-2">{T("Nonaktif", "Inactive")}</th>
                    <th className="px-3 py-2">{T("Stok habis", "Out of stock")}</th>
                    <th className="px-3 py-2">{T("Pernah membeli kategori", "Bought the category")}</th>
                    <th className="px-3 py-2">{T("Layak ditawari", "Eligible")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.categories.map((c) => (
                    <tr key={c.category} className="border-t border-[#EEF2F6]">
                      <td className="px-3 py-2 font-medium text-[#102A43]">{c.category}</td>
                      <td className="px-3 py-2">{c.item_type === "SERVICE" ? T("Layanan", "Service") : T("Produk", "Product")}</td>
                      <td className="px-3 py-2">{formatCount(c.items)}</td>
                      <td className="px-3 py-2 text-[#16805D]">{formatCount(c.offerable)}</td>
                      <td className="px-3 py-2">{formatCount(c.inactive)}</td>
                      <td className="px-3 py-2">{formatCount(c.out_of_stock)}</td>
                      <td className="px-3 py-2">{formatCount(c.buyers)}</td>
                      <td className="px-3 py-2">{formatCount(c.eligible_customers)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-[#718198]">
              {T("\"Layak ditawari\" = pelanggan yang pernah membeli kategori itu dan masih punya minimal satu item aktif & tersedia yang belum dibelinya dalam 90 hari. Data sintetis belum berisi stok awal, jadi stok habis baru muncul setelah tim Product mencatat stok di Product Catalog.",
                "\"Eligible\" = customers who bought the category and still have at least one active, available item they have not bought in 90 days. The synthetic data has no opening stock, so out-of-stock only appears once Product records stock in the Product Catalog.")}
            </p>
          </section>
        </>
      )}
    </div>
  );
}

export function ProductInsights({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const insights = useApi("/api/product/insights", {
    start_date: startDate,
    end_date: endDate,
  });
  const data = insights.data || {};
  const factualPanels = [
    {
      title: "Best Performing Products",
      rows: data.top_products_by_item_revenue || [],
      label: (row) => row.product_name,
      key: (row) => row.product_id,
      measure: "product_item_revenue",
      format: formatCurrency,
    },
    {
      title: "Observed Product Performance by Branch",
      rows: data.observed_branch_performance || [],
      label: (row) => `${row.branch_name} — ${row.product_name}`,
      key: (row) => `${row.branch_id}-${row.product_id}`,
      measure: "product_item_revenue",
      format: formatCurrency,
    },
    {
      title: "Observed Product Associations",
      rows: data.observed_product_associations || [],
      label: (row) => `${row.product_name_a} + ${row.product_name_b}`,
      key: (row) => `${row.product_id_a}-${row.product_id_b}`,
      measure: "co_purchase_transactions",
      format: formatCount,
      note: isID
        ? "Asosiasi deskriptif; bukan rekomendasi otomatis."
        : "Descriptive associations; not automated recommendations.",
    },
    {
      title: "Observed Customer Product Purchases",
      rows: data.observed_customer_product_purchases || [],
      label: (row) => `${row.customer_id} — ${row.product_name}`,
      key: (row) => `${row.customer_id}-${row.product_id}`,
      measure: "units_purchased",
      format: formatCount,
      note: isID
        ? "Jumlah unit dari transaksi Completed; hanya customer_id, tanpa skor preferensi."
        : "Units from Completed transactions; customer_id only, with no preference score.",
    },
  ];
  const availableFactualPanels = factualPanels.filter(
    (panel) => panel.rows.length > 0,
  );
  const growth = data.product_growth_comparison || {};
  return (
    <ProductPage
      language={language}
      title="Product Insights"
      description={{
        id: "Insight produk hanya ditampilkan jika didukung temuan dan data aktual yang dapat ditelusuri.",
        en: "Product insights are shown only when supported by traceable findings and actual data.",
      }}
      apiConnected
    >
      <section className="grid grid-cols-1 gap-3 rounded-xl border border-[#E3E8EF] bg-white p-4 sm:grid-cols-2">
        <DateRangeFields language={language} startDate={startDate} endDate={endDate} onStartDate={setStartDate} onEndDate={setEndDate} />
        <p className="text-xs leading-5 text-[#8290A1] sm:col-span-2">
          {isID
            ? "Pilih tanggal mulai dan selesai untuk melihat perubahan revenue dibanding periode sebelumnya."
            : "Select a start and end date to see revenue changes against the previous period."}
        </p>
      </section>
      <ApiState loading={insights.loading} error={insights.error} retry={insights.retry} language={language} />
      {availableFactualPanels.length > 0 && (
        <section className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          {availableFactualPanels.map((panel) => (
            <article key={panel.title} className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
              <div className="mb-4 flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#EAF2FF] text-[#1455A0]"><Lightbulb size={19} /></span>
                <h2 className="font-semibold text-[#011D3F]">{panel.title}</h2>
              </div>
              {panel.note && <p className="mb-3 text-xs leading-5 text-[#8290A1]">{panel.note}</p>}
              <ul className="space-y-3">
                {panel.rows.slice(0, 5).map((row) => (
                  <li key={panel.key(row)} className="flex items-start justify-between gap-4 border-t border-[#E3E8EF] pt-3 text-sm">
                    <span className="font-medium text-[#52677F]">{panel.label(row)}</span>
                    <span className="shrink-0 font-semibold text-[#011D3F]">{panel.format(row[panel.measure])}</span>
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </section>
      )}
      {growth.status === "AVAILABLE" && (growth.items || []).length > 0 && (
        <section className="space-y-4 rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
          <div>
            <h2 className="font-semibold text-[#011D3F]">
              {isID ? "Perubahan Revenue Produk" : "Product Revenue Change"}
            </h2>
            <p className="text-xs leading-5 text-[#8290A1]">
              {isID
                ? `Periode ${growth.current_period.start_date}–${growth.current_period.end_date} dibanding ${growth.comparison_period.start_date}–${growth.comparison_period.end_date}. Nilai adalah revenue item aktual, bukan profit.`
                : `Period ${growth.current_period.start_date}–${growth.current_period.end_date} compared with ${growth.comparison_period.start_date}–${growth.comparison_period.end_date}. Values are actual item revenue, not profit.`}
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[850px] text-left text-sm">
              <thead className="bg-[#F7F9FC] text-xs text-[#5A6B80]">
                <tr>
                  {[isID ? "Produk" : "Product", isID ? "Revenue periode dipilih" : "Selected-period revenue", isID ? "Revenue periode pembanding" : "Comparison-period revenue", isID ? "Perubahan" : "Change", isID ? "Perubahan %" : "Change %"].map((item) => <th key={item} className="px-3 py-2">{item}</th>)}
                </tr>
              </thead>
              <tbody>
                {growth.items.slice(0, 10).map((row) => (
                  <tr key={row.product_id} className="border-t border-[#E3E8EF]">
                    <td className="px-3 py-2">{row.product_name}</td>
                    <td className="px-3 py-2">{formatCurrency(row.current_item_revenue)}</td>
                    <td className="px-3 py-2">{formatCurrency(row.comparison_item_revenue)}</td>
                    <td className="px-3 py-2">{formatCurrency(row.revenue_change)}</td>
                    <td className="px-3 py-2">{row.growth_percent === null ? "—" : `${Number(row.growth_percent).toFixed(2)}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs leading-5 text-[#8290A1]">
            {isID
              ? "Jika revenue periode pembanding nol, persentase perubahan tidak terdefinisi dan ditampilkan sebagai —."
              : "When comparison-period revenue is zero, percentage change is undefined and shown as —."}
          </p>
        </section>
      )}
    </ProductPage>
  );
}
