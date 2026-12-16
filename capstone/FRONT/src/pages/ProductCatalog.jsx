import { useState } from "react";
import { Plus } from "lucide-react";
import ModuleIntro from "../components/ModuleIntro";
import { ApiState } from "../components/ApiData";
import { MetricCard, Notice, SelectField, StatusBadge } from "../components/WorkflowUi";
import { newRequestId } from "../data/workflowOptions";
import useApi from "../hooks/useApi";
import { postApi } from "../services/api";
import { formatCount, formatCurrency } from "../utils/format";

const INPUT = "rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal";
const STOCK_TONE = { OK: "APPROVED", LOW: "SUBMITTED", OUT_OF_STOCK: "REJECTED", NOT_RECORDED: "DRAFT", NOT_TRACKED: "DRAFT" };

function Field({ label, children }) {
  return <label className="grid gap-1 text-xs font-semibold text-[#52677F]">{label}{children}</label>;
}

function AddItemForm({ isID, canEdit, onDone }) {
  const [form, setForm] = useState({ item_type: "PRODUCT", name: "", category: "", price: "", initial_stock: "" });
  const [notice, setNotice] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(event) {
    event.preventDefault();
    setNotice(null);
    try {
      const body = { item_type: form.item_type, name: form.name.trim(), category: form.category.trim(), price: Number(form.price) };
      if (form.item_type === "PRODUCT" && form.initial_stock !== "") body.initial_stock = Number(form.initial_stock);
      const result = await postApi("/api/product/items", body);
      setNotice({ tone: "success", text: result.message });
      setForm({ item_type: form.item_type, name: "", category: "", price: "", initial_stock: "" });
      onDone();
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    }
  }

  if (!canEdit) return <Notice tone="info">{isID ? "Hanya peran Product yang dapat menambah item dan mencatat stok." : "Only the Product role can add items and record stock."}</Notice>;
  return (
    <form onSubmit={submit} className="rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
      <h2 className="font-semibold text-[#102A43]">{isID ? "Tambah produk / layanan" : "Add product / service"}</h2>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Field label={isID ? "Jenis" : "Type"}>
          <select value={form.item_type} onChange={set("item_type")} className={INPUT}>
            <option value="PRODUCT">{isID ? "Produk" : "Product"}</option>
            <option value="SERVICE">{isID ? "Layanan (treatment)" : "Service (treatment)"}</option>
          </select>
        </Field>
        <Field label={isID ? "Nama" : "Name"}><input value={form.name} onChange={set("name")} className={INPUT} required minLength={3} /></Field>
        <Field label={isID ? "Kategori" : "Category"}><input value={form.category} onChange={set("category")} className={INPUT} required minLength={2} placeholder="Skincare" /></Field>
        <Field label={isID ? "Harga (Rp)" : "Price (IDR)"}><input type="number" min="1" value={form.price} onChange={set("price")} className={INPUT} required /></Field>
        {form.item_type === "PRODUCT" && (
          <Field label={isID ? "Stok awal (opsional)" : "Initial stock (optional)"}><input type="number" min="0" value={form.initial_stock} onChange={set("initial_stock")} className={INPUT} /></Field>
        )}
      </div>
      <button type="submit" className="mt-3 inline-flex items-center gap-1.5 rounded-md bg-[#0868B2] px-4 py-2 text-sm font-semibold text-white">
        <Plus size={15} /> {isID ? "Tambah item" : "Add item"}
      </button>
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
    </form>
  );
}

function ItemDetail({ isID, item, canEdit, onChanged, onClose }) {
  const history = useApi(`/api/product/items/${item.item_id}`);
  const [move, setMove] = useState({ movement_type: item.stock == null ? "SET" : "IN", quantity: "", reason: "" });
  const [statusReason, setStatusReason] = useState("");
  const [notice, setNotice] = useState(null);
  const data = history.data || {};

  async function run(path, body) {
    setNotice(null);
    try {
      const result = await postApi(path, body);
      setNotice({ tone: "success", text: result.message });
      history.retry();
      onChanged();
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
    }
  }

  return (
    <section className="rounded-xl border-2 border-[#BFD7EE] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-[#102A43]">{item.item_id} · {item.name}</h2>
        <button type="button" onClick={onClose} className="text-sm font-semibold text-[#0868B2]">{isID ? "Tutup" : "Close"}</button>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-4">
        <MetricCard label={isID ? "Unit terjual" : "Units sold"} value={formatCount(item.units_sold)} />
        <MetricCard label="Revenue" value={formatCurrency(item.revenue)} />
        <MetricCard label={isID ? "Stok" : "Stock"} value={item.item_type === "SERVICE" ? (isID ? "Tidak dilacak" : "Not tracked") : item.stock == null ? (isID ? "Belum dicatat" : "Not recorded") : formatCount(item.stock)} note={item.stock_status} />
        <MetricCard label={isID ? "Status" : "Status"} value={item.is_active ? (isID ? "Aktif" : "Active") : (isID ? "Nonaktif" : "Inactive")} note={item.recommendable ? (isID ? "Boleh direkomendasikan" : "Recommendable") : (isID ? "Tidak direkomendasikan" : "Not recommended")} />
      </div>
      {canEdit && (
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          {item.item_type === "PRODUCT" && (
            <div className="rounded-lg border border-[#E3E8EF] p-3">
              <h3 className="text-sm font-semibold text-[#102A43]">{isID ? "Catat stok" : "Record stock"}</h3>
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                <Field label={isID ? "Jenis" : "Type"}>
                  <select value={move.movement_type} onChange={(e) => setMove({ ...move, movement_type: e.target.value })} className={INPUT}>
                    <option value="SET">{isID ? "SET (stock opname)" : "SET (count)"}</option>
                    <option value="IN">{isID ? "IN (barang masuk)" : "IN (received)"}</option>
                    <option value="OUT">{isID ? "OUT (keluar/rusak)" : "OUT (issued/damaged)"}</option>
                  </select>
                </Field>
                <Field label={isID ? "Jumlah" : "Quantity"}><input type="number" min="0" value={move.quantity} onChange={(e) => setMove({ ...move, quantity: e.target.value })} className={INPUT} /></Field>
                <Field label={isID ? "Alasan" : "Reason"}><input value={move.reason} onChange={(e) => setMove({ ...move, reason: e.target.value })} className={INPUT} /></Field>
              </div>
              <button type="button" disabled={move.quantity === "" || move.reason.trim().length < 3}
                onClick={() => run(`/api/product/items/${item.item_id}/stock`, { request_id: newRequestId(), movement_type: move.movement_type, quantity: Number(move.quantity), reason: move.reason })}
                className="mt-2 rounded-md bg-[#0868B2] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-40">{isID ? "Simpan stok" : "Save stock"}</button>
            </div>
          )}
          <div className="rounded-lg border border-[#E3E8EF] p-3">
            <h3 className="text-sm font-semibold text-[#102A43]">{item.is_active ? (isID ? "Nonaktifkan item" : "Deactivate item") : (isID ? "Aktifkan item" : "Activate item")}</h3>
            <Field label={isID ? "Alasan" : "Reason"}><input value={statusReason} onChange={(e) => setStatusReason(e.target.value)} className={INPUT} /></Field>
            <button type="button" disabled={statusReason.trim().length < 3}
              onClick={() => run(`/api/product/items/${item.item_id}/status`, { is_active: !item.is_active, reason: statusReason })}
              className="mt-2 rounded-md border border-[#DCE3EC] px-3 py-1.5 text-sm font-semibold text-[#102A43] disabled:opacity-40">{item.is_active ? (isID ? "Nonaktifkan" : "Deactivate") : (isID ? "Aktifkan" : "Activate")}</button>
          </div>
        </div>
      )}
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
      <ApiState loading={history.loading} error={history.error} retry={history.retry} />
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <h3 className="text-sm font-semibold text-[#102A43]">{isID ? "Riwayat penjualan per bulan" : "Monthly sales history"}</h3>
          <table className="mt-2 w-full text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs uppercase text-[#5A6B80]"><tr><th className="px-2 py-1.5">{isID ? "Bulan" : "Month"}</th><th className="px-2 py-1.5">Unit</th><th className="px-2 py-1.5">{isID ? "Pembeli" : "Buyers"}</th><th className="px-2 py-1.5">Revenue</th></tr></thead>
            <tbody>{(data.monthly_sales || []).map((m) => (
              <tr key={m.month} className="border-t border-[#E3E8EF]"><td className="px-2 py-1">{m.month.slice(0, 7)}</td><td className="px-2 py-1">{formatCount(m.units)}</td><td className="px-2 py-1">{formatCount(m.buyers)}</td><td className="px-2 py-1">{formatCurrency(m.revenue)}</td></tr>
            ))}</tbody>
          </table>
          {data.monthly_sales && !data.monthly_sales.length && <p className="mt-2 text-sm text-[#52677F]">{isID ? "Belum ada penjualan." : "No sales yet."}</p>}
        </div>
        <div>
          <h3 className="text-sm font-semibold text-[#102A43]">{isID ? "Mutasi stok & perubahan status" : "Stock movements & status changes"}</h3>
          <ul className="mt-2 space-y-1 text-xs text-[#52677F]">
            {(data.stock_movements || []).map((m) => (
              <li key={m.movement_id}>{m.created_at.slice(0, 16).replace("T", " ")} · <strong>{m.movement_type} {m.quantity}</strong> → {m.stock_after} · {m.reason} · {m.actor_role}</li>
            ))}
            {(data.status_changes || []).map((c) => (
              <li key={c.created_at}>{c.created_at.slice(0, 16).replace("T", " ")} · <strong>{c.is_active ? "ACTIVE" : "INACTIVE"}</strong> · {c.reason} · {c.actor_role}</li>
            ))}
            {!(data.stock_movements || []).length && !(data.status_changes || []).length && <li>{isID ? "Belum ada mutasi." : "No movements yet."}</li>}
          </ul>
        </div>
      </div>
    </section>
  );
}

export default function ProductCatalog({ language = "English", role = "Product" }) {
  const isID = language === "Bahasa Indonesia";
  const canEdit = role === "Product";
  const [search, setSearch] = useState("");
  const [itemType, setItemType] = useState("");
  const [stockFilter, setStockFilter] = useState("");
  const [selected, setSelected] = useState(null);
  const catalog = useApi("/api/product/items", { search: search || undefined, item_type: itemType || undefined });
  const items = (catalog.data?.items || []).filter((i) => !stockFilter || i.stock_status === stockFilter);
  const summary = catalog.data?.summary || {};
  const selectedItem = selected && (catalog.data?.items || []).find((i) => i.item_id === selected);

  return (
    <div className="space-y-6">
      <ModuleIntro language={language} eyebrow="PRODUCT" title="Product Catalog"
        description={{
          id: "Tambah produk/layanan, catat stok (SET/IN/OUT), aktifkan atau nonaktifkan, dan lihat riwayat penjualan per item. Item nonaktif atau stok habis tidak direkomendasikan di Customer 360.",
          en: "Add products/services, record stock (SET/IN/OUT), activate or deactivate, and see per-item sales history. Inactive or out-of-stock items are not recommended in Customer 360.",
        }} />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard label="Item" value={formatCount(summary.items)} />
        <MetricCard label={isID ? "Aktif" : "Active"} value={formatCount(summary.active)} />
        <MetricCard label={isID ? "Stok menipis (≤10)" : "Low stock (≤10)"} value={formatCount(summary.low_stock)} tone="warning" />
        <MetricCard label={isID ? "Stok habis" : "Out of stock"} value={formatCount(summary.out_of_stock)} />
        <MetricCard label={isID ? "Stok belum dicatat" : "Stock not recorded"} value={formatCount(summary.stock_not_recorded)} />
      </div>
      {catalog.data?.rule && <Notice tone="info">{catalog.data.rule}</Notice>}
      <AddItemForm isID={isID} canEdit={canEdit} onDone={catalog.retry} />
      {selectedItem && <ItemDetail key={selectedItem.item_id} isID={isID} item={selectedItem} canEdit={canEdit} onChanged={catalog.retry} onClose={() => setSelected(null)} />}
      <section className="space-y-3 rounded-xl border border-[#E3E8EF] bg-white p-4 shadow-sm">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label={isID ? "Cari" : "Search"}><input type="search" value={search} onChange={(e) => setSearch(e.target.value)} className={INPUT} placeholder={isID ? "Nama, ID, kategori" : "Name, ID, category"} /></Field>
          <SelectField label={isID ? "Jenis" : "Type"} value={itemType} onChange={setItemType} allLabel={isID ? "Semua" : "All"}
            options={[{ value: "PRODUCT", label: isID ? "Produk" : "Product" }, { value: "SERVICE", label: isID ? "Layanan" : "Service" }]} />
          <SelectField label={isID ? "Status stok" : "Stock status"} value={stockFilter} onChange={setStockFilter} allLabel={isID ? "Semua" : "All"}
            options={["OK", "LOW", "OUT_OF_STOCK", "NOT_RECORDED", "NOT_TRACKED"].map((v) => ({ value: v, label: v }))} />
        </div>
        <ApiState loading={catalog.loading} error={catalog.error} retry={catalog.retry} />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-sm">
            <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase text-[#5A6B80]">
              <tr>{(isID ? ["ID", "Nama", "Jenis", "Kategori", "Harga", "Terjual", "Revenue", "Stok", "Status"] : ["ID", "Name", "Type", "Category", "Price", "Sold", "Revenue", "Stock", "Status"]).map((h) => <th key={h} className="px-3 py-2">{h}</th>)}</tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.item_id} className="border-t border-[#E3E8EF] hover:bg-[#F8FAFC]">
                  <td className="px-3 py-2 font-mono text-xs">{i.item_id}</td>
                  <td className="px-3 py-2"><button type="button" onClick={() => setSelected(i.item_id)} className="font-semibold text-[#0868B2] hover:underline">{i.name}</button>{i.added_in_platform && <span className="ml-1 text-xs text-[#16805D]">{isID ? "baru" : "new"}</span>}</td>
                  <td className="px-3 py-2">{i.item_type}</td>
                  <td className="px-3 py-2">{i.category}</td>
                  <td className="px-3 py-2">{formatCurrency(i.price)}</td>
                  <td className="px-3 py-2">{formatCount(i.units_sold)}</td>
                  <td className="px-3 py-2">{formatCurrency(i.revenue)}</td>
                  <td className="px-3 py-2"><StatusBadge value={STOCK_TONE[i.stock_status]} label={i.stock == null ? i.stock_status : `${i.stock} · ${i.stock_status}`} /></td>
                  <td className="px-3 py-2">{i.is_active ? (isID ? "Aktif" : "Active") : (isID ? "Nonaktif" : "Inactive")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
