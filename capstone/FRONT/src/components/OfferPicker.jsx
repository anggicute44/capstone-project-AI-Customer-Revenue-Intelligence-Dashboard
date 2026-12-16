import useApi from "../hooks/useApi";
import { formatCurrency } from "../utils/format";

/**
 * Campaign offer chosen from the Product team's catalogue: only active items with stock.
 * value = catalogue item_id; onChange(itemId, item).
 */
export default function OfferPicker({ isID, value, onChange, label, legacyName }) {
  const catalog = useApi("/api/workflow/offer-catalog");
  const items = catalog.data?.items || [];
  const groups = {};
  items.forEach((item) => {
    const key = `${item.item_type === "SERVICE" ? (isID ? "Layanan" : "Service") : (isID ? "Produk" : "Product")} · ${item.category}`;
    (groups[key] = groups[key] || []).push(item);
  });
  const selected = items.find((item) => item.item_id === value);
  return (
    <label className="block text-sm">
      <span className="font-medium text-[#334E68]">{label || (isID ? "Penawaran (dari katalog Product)" : "Offer (from Product catalogue)")}</span>
      <select
        value={value || ""}
        onChange={(event) => onChange(event.target.value, items.find((item) => item.item_id === event.target.value))}
        className="mt-1 w-full rounded-md border border-[#C9D4E1] bg-white px-3 py-2 text-sm text-[#102A43]"
      >
        <option value="">{catalog.loading ? (isID ? "Memuat katalog…" : "Loading catalogue…") : (isID ? "— pilih item —" : "— pick an item —")}</option>
        {Object.entries(groups).map(([group, list]) => (
          <optgroup key={group} label={group}>
            {list.map((item) => (
              <option key={item.item_id} value={item.item_id}>
                {item.item_id} · {item.name} · {formatCurrency(item.price)}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      <span className="mt-1 block text-xs text-[#718198]">
        {catalog.error
          ? catalog.error
          : selected
            ? (isID ? `Kategori ${selected.category}. ` : `Category ${selected.category}. `)
            : legacyName && !value
              ? (isID ? `Saat ini: "${legacyName}" (teks bebas, tidak terhubung ke katalog). ` : `Now: "${legacyName}" (free text, not in the catalogue). `)
              : ""}
        {catalog.data && (isID
          ? `${items.length} item aktif & tersedia; ${catalog.data.excluded} item nonaktif/habis disembunyikan (diatur tim Product).`
          : `${items.length} active, available items; ${catalog.data.excluded} inactive/out-of-stock items hidden (set by Product).`)}
      </span>
    </label>
  );
}
