export function MetricCard({ label, value, note, tone = "default" }) {
  const toneClass =
    tone === "accent"
      ? "border-[#BFD8F2] bg-[#F3F8FE]"
      : "border-[#E3E8EF] bg-white";
  return (
    <article className={`rounded-xl border p-4 shadow-sm ${toneClass}`}>
      <p className="text-xs font-semibold uppercase tracking-wide text-[#718198]">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-[#102A43]">{value}</p>
      {note && <p className="mt-1 text-xs leading-5 text-[#8290A1]">{note}</p>}
    </article>
  );
}

const BADGE_STYLES = {
  PENDING: "bg-[#FFF3E8] text-[#B45309]",
  DRAFT: "bg-[#EEF2F7] text-[#4B5D73]",
  SUBMITTED: "bg-[#FFF3E8] text-[#B45309]",
  APPROVED: "bg-[#E8F1FC] text-[#1455A0]",
  APPROVED_BLOCKED: "bg-[#FDECEC] text-[#B42318]",
  LAUNCHED: "bg-[#E8F5EF] text-[#16805D]",
  EXECUTED: "bg-[#E8F5EF] text-[#16805D]",
  COMPLETED: "bg-[#E8F5EF] text-[#16805D]",
  REJECTED: "bg-[#FDECEC] text-[#B42318]",
  CANCELLED: "bg-[#EEF2F7] text-[#4B5D73]",
  BLOCKED: "bg-[#FDECEC] text-[#B42318]",
  ALLOWED: "bg-[#E8F5EF] text-[#16805D]",
  LIVE: "bg-[#E8F5EF] text-[#16805D]",
  BACKTEST: "bg-[#FFF3E8] text-[#B45309]",
  AWAITING_DATA: "bg-[#EEF2F7] text-[#4B5D73]",
  PARTIAL_DATA: "bg-[#FFF3E8] text-[#B45309]",
  TREATMENT: "bg-[#E8F1FC] text-[#1455A0]",
  CONTROL: "bg-[#EEF2F7] text-[#4B5D73]",
};

export function StatusBadge({ value, label }) {
  return (
    <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${BADGE_STYLES[value] || "bg-[#EEF2F7] text-[#4B5D73]"}`}>
      {label || value}
    </span>
  );
}

export function Notice({ children, tone = "info" }) {
  const style =
    tone === "warn"
      ? "border-[#F1D6A8] bg-[#FFF8EF] text-[#87521A]"
      : tone === "error"
        ? "border-[#F5C2C0] bg-[#FDF2F2] text-[#B42318]"
        : tone === "success"
          ? "border-[#BFE3D2] bg-[#F0FAF5] text-[#16805D]"
          : "border-[#D5E5F4] bg-[#F3F8FE] text-[#1E4E7E]";
  return <div className={`rounded-xl border px-4 py-3 text-sm leading-6 ${style}`}>{children}</div>;
}

export function SelectField({ label, value, onChange, options, allLabel }) {
  return (
    <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
      {label}
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm font-normal text-[#172033]"
      >
        {allLabel !== undefined && <option value="">{allLabel}</option>}
        {options.map((option) =>
          typeof option === "string" ? (
            <option key={option} value={option}>{option}</option>
          ) : (
            <option key={option.value} value={option.value}>{option.label}</option>
          ),
        )}
      </select>
    </label>
  );
}

