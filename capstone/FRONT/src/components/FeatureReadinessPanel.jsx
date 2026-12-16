const STATUS_STYLES = {
  Available: "bg-[#E8F5EF] text-[#16805D]",
  Partial: "bg-[#FFF3E8] text-[#B45309]",
  "Data Not Available": "bg-slate-100 text-slate-600",
  "Not Implemented": "bg-[#FDECEC] text-[#B42318]",
};

function statusLabel(status, isID) {
  if (!isID) return status;
  return {
    Available: "Tersedia",
    Partial: "Parsial",
    "Data Not Available": "Data Tidak Tersedia",
    "Not Implemented": "Belum Diimplementasikan",
  }[status] || status;
}

export default function FeatureReadinessPanel({
  items,
  language = "English",
  title,
}) {
  const isID = language === "Bahasa Indonesia";
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <h2 className="mb-4 font-semibold text-[#011D3F]">{title}</h2>
      <ul className="space-y-3">
        {items.map((item) => (
          <li
            key={item.name}
            className="flex flex-col gap-2 border-t border-[#E3E8EF] pt-3 sm:flex-row sm:items-start sm:justify-between"
          >
            <div className="min-w-0">
              <p className="text-sm font-medium text-[#173D68]">{item.name}</p>
              <p className="mt-1 text-xs leading-5 text-[#8290A1]">
                {isID ? item.id : item.en}
              </p>
            </div>
            <span
              className={`shrink-0 self-start rounded-full px-2.5 py-1 text-xs font-semibold ${STATUS_STYLES[item.status] || STATUS_STYLES["Data Not Available"]}`}
            >
              {statusLabel(item.status, isID)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
