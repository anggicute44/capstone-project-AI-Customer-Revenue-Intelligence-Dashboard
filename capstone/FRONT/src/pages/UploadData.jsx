import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Building2, CheckCircle2, ChevronDown, ChevronRight, Cpu, Download, History, Loader2, Plus, Search, Upload } from "lucide-react";
import { getApiResponse, postApi, uploadFiles } from "../services/api";

const COMPANY_KEY = "vteki-upload-company";
const FILE_TABLES = ["customers", "products", "services", "transactions", "transaction_items", "refunds", "complaints"];
const REQUIRED_TABLES = ["customers", "transactions"];
const T = (isID, id, en) => (isID ? id : en);

function loadCompany() {
  try {
    return window.localStorage.getItem(COMPANY_KEY) || "";
  } catch {
    return "";
  }
}

function saveCompany(id) {
  try {
    if (id) window.localStorage.setItem(COMPANY_KEY, id);
  } catch {
    /* penyimpanan browser tidak tersedia */
  }
}

const fmt = (v, isID) =>
  v === null || v === undefined || !Number.isFinite(Number(v))
    ? "—"
    : new Intl.NumberFormat(isID ? "id-ID" : "en-US").format(Number(v));

function downloadTemplate(name, columns) {
  const url = URL.createObjectURL(new Blob([columns.join(",") + "\n"], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function Card({ step, title, subtitle, children }) {
  return (
    <section className="rounded-lg border border-[#E3E8EF] bg-white p-5">
      <div className="mb-4 flex items-start gap-3">
        {step && (
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#011D3F] text-sm font-semibold text-white">
            {step}
          </span>
        )}
        <div>
          <h2 className="font-semibold text-[#011D3F]">{title}</h2>
          {subtitle && <p className="mt-1 text-sm text-[#5A6B80]">{subtitle}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

function Notice({ tone = "info", children }) {
  const style = {
    info: "border-[#C9DDF2] bg-[#F2F8FE] text-[#0B3B6B]",
    warn: "border-amber-200 bg-amber-50 text-amber-800",
    error: "border-red-200 bg-red-50 text-red-700",
    ok: "border-emerald-200 bg-emerald-50 text-emerald-800",
  }[tone];
  return <div className={`rounded-md border px-3 py-2 text-sm ${style}`}>{children}</div>;
}

function Button({ children, busy, disabled, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled || busy}
      className="inline-flex items-center gap-2 rounded-md bg-[#011D3F] px-3 py-2 text-sm font-semibold text-white hover:bg-[#0B2E5C] disabled:cursor-not-allowed disabled:opacity-50"
    >
      {busy && <Loader2 size={15} className="animate-spin" />}
      {children}
    </button>
  );
}

export default function UploadData({ language }) {
  const isID = language === "Bahasa Indonesia";
  const [status, setStatus] = useState(null);
  const [companies, setCompanies] = useState([]);
  const [companyId, setCompanyId] = useState(loadCompany());
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState(null);
  const [newName, setNewName] = useState("");
  const [newIndustry, setNewIndustry] = useState("");
  const [files, setFiles] = useState({});
  const [label, setLabel] = useState("");
  const [resultsKey, setResultsKey] = useState(0);

  const refreshCompanies = useCallback(async () => {
    const res = await getApiResponse("/api/platform/companies");
    setCompanies(res.data || []);
    return res.data || [];
  }, []);

  const refreshDetail = useCallback(async (id) => {
    if (!id) return setDetail(null);
    try {
      const res = await getApiResponse(`/api/platform/companies/${id}`);
      setDetail(res.data);
    } catch (e) {
      setDetail(null);
      setMessage({ tone: "error", text: e.message });
    }
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const st = await getApiResponse("/api/platform/status");
        setStatus(st.data);
        if (!st.data?.available) return;
        const list = await refreshCompanies();
        setCompanyId(list.find((c) => c.company_id === companyId) ? companyId : list[0]?.company_id || "");
      } catch (e) {
        setStatus({ available: false, reason: e.message });
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    saveCompany(companyId);
    refreshDetail(companyId);
  }, [companyId, refreshDetail]);

  const run = async (key, fn, okText) => {
    setBusy(key);
    setMessage(null);
    try {
      await fn();
      setMessage({ tone: "ok", text: okText });
    } catch (e) {
      setMessage({ tone: "error", text: e.message });
    } finally {
      setBusy("");
    }
  };

  const createCompany = () =>
    run(
      "create",
      async () => {
        const res = await postApi("/api/platform/companies", { name: newName, industry: newIndustry });
        await refreshCompanies();
        setCompanyId(res.data.company_id);
        setNewName("");
        setNewIndustry("");
      },
      T(isID, "Perusahaan dibuat. Lanjut upload data.", "Company created. Continue with the upload."),
    );

  const doUpload = () =>
    run(
      "upload",
      async () => {
        const fd = new FormData();
        fd.append("label", label);
        Object.entries(files).forEach(([k, f]) => f && fd.append(k, f));
        await uploadFiles(`/api/platform/companies/${companyId}/upload`, fd);
        setFiles({});
        setLabel("");
        document.querySelectorAll("input[data-upload-file]").forEach((el) => (el.value = ""));
        await refreshDetail(companyId);
        await refreshCompanies();
      },
      T(isID, "Upload diterima dan sudah divalidasi.", "Upload accepted and validated."),
    );

  const doInfer = () =>
    run(
      "infer",
      async () => {
        await postApi(`/api/platform/companies/${companyId}/infer`);
        await refreshDetail(companyId);
        setResultsKey((k) => k + 1);
      },
      T(isID, "Fitur dihitung dan inferensi selesai. Hasil churn, CLV, dan RFM sudah diperbarui.", "Features computed and inference finished."),
    );

  const contract = status?.contract || {};
  const data = detail?.data || {};
  const lastUpload = detail?.uploads?.[0];

  if (status && !status.available) {
    return (
      <div className="space-y-4 p-6">
        <h1 className="text-2xl font-semibold text-[#011D3F]">Upload Data</h1>
        <Notice tone="warn">
          {T(isID, "Fitur upload belum tersedia di server ini.", "Upload is not available on this server.")}
          <div className="mt-1 text-xs opacity-80">{status.reason}</div>
        </Notice>
      </div>
    );
  }

  return (
    <div className="space-y-5 p-6">
      <header className="rounded-lg border border-[#E3E8EF] bg-gradient-to-r from-[#F2F8FE] to-white p-5">
        <p className="text-xs font-semibold tracking-widest text-[#0868B2]">DATA</p>
        <h1 className="mt-1 text-2xl font-semibold text-[#011D3F]">Upload Data</h1>
        <p className="mt-1 text-sm text-[#5A6B80]">
          {T(
            isID,
            "Masukkan data mentah perusahaan dalam bentuk CSV sesuai template. Setiap file divalidasi (kolom wajib, format, duplikat, relasi antar tabel) lalu disimpan per perusahaan.",
            "Upload a company's raw data as CSV files following the template. Each file is validated and stored per company.",
          )}
        </p>
      </header>

      {message && <Notice tone={message.tone}>{message.text}</Notice>}

      <Card step="1" title={T(isID, "Pilih atau buat perusahaan", "Choose or create a company")}
        subtitle={T(isID, "Data setiap perusahaan disimpan terpisah.", "Each company's data is stored separately.")}>
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <label className="text-xs font-semibold text-[#5A6B80]">{T(isID, "Perusahaan aktif", "Active company")}</label>
            <select value={companyId} onChange={(e) => setCompanyId(e.target.value)}
              className="mt-1 w-full rounded-md border border-[#DCE3EC] bg-white px-3 py-2 text-sm">
              <option value="">{T(isID, "— belum ada, buat dulu —", "— none yet —")}</option>
              {companies.map((c) => (
                <option key={c.company_id} value={c.company_id}>{c.name} {c.industry ? `· ${c.industry}` : ""}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="text-xs font-semibold text-[#5A6B80]">{T(isID, "Perusahaan baru", "New company")}</label>
            <div className="mt-1 flex flex-wrap gap-2">
              <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder={T(isID, "Nama perusahaan", "Company name")}
                className="min-w-0 flex-1 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
              <input value={newIndustry} onChange={(e) => setNewIndustry(e.target.value)} placeholder={T(isID, "Industri", "Industry")}
                className="w-36 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
              <Button onClick={createCompany} busy={busy === "create"} disabled={newName.trim().length < 2}>
                <Plus size={15} /> {T(isID, "Buat", "Create")}
              </Button>
            </div>
          </div>
        </div>
      </Card>

      {companyId ? (
        <>
          <Card step="2" title={T(isID, "Upload file CSV", "Upload CSV files")}
            subtitle={T(isID, "Tanda * wajib untuk upload pertama. Upload berikutnya ditambahkan ke data yang sudah ada; baris yang sudah pernah di-upload diabaikan.", "* required for the first upload. Later uploads are appended.")}>
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
              {FILE_TABLES.map((t) => {
                const spec = contract[t] || {};
                return (
                  <div key={t} className="rounded-md border border-[#E3E8EF] p-3">
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-semibold text-[#011D3F]">
                        {spec.file || t} {REQUIRED_TABLES.includes(t) && <span className="text-red-600">*</span>}
                      </span>
                      <button type="button" onClick={() => downloadTemplate(`template_${spec.file || t}`, [...(spec.required || []), ...(spec.optional || [])])}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-[#0868B2]">
                        <Download size={12} /> template
                      </button>
                    </div>
                    <p className="mt-1 text-[11px] leading-4 text-[#8290A1]">{T(isID, "Wajib", "Required")}: {(spec.required || []).join(", ")}</p>
                    <input data-upload-file type="file" accept=".csv,text/csv"
                      onChange={(e) => setFiles((f) => ({ ...f, [t]: e.target.files?.[0] || null }))} className="mt-2 w-full text-xs" />
                    <p className="mt-1 text-[11px] text-[#5A6B80]">{T(isID, "Tersimpan", "Stored")}: {fmt(data[t]?.rows, isID)} {T(isID, "baris", "rows")}</p>
                  </div>
                );
              })}
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder={T(isID, "Keterangan, mis. Data Jan 2025 – Jun 2026", "Label")}
                className="w-80 max-w-full rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
              <Button onClick={doUpload} busy={busy === "upload"} disabled={!Object.values(files).some(Boolean)}>
                <Upload size={15} /> {busy === "upload" ? T(isID, "Mengunggah & memvalidasi…", "Uploading…") : T(isID, "Upload & validasi", "Upload & validate")}
              </Button>
              {data.period && (
                <span className="text-sm text-[#5A6B80]">
                  <CheckCircle2 size={14} className="mr-1 inline text-emerald-600" />
                  {T(isID, "Periode transaksi", "Transaction period")}: <b>{data.period[0]}</b> s.d. <b>{data.period[1]}</b>
                </span>
              )}
            </div>
            {lastUpload && <UploadReport report={lastUpload} isID={isID} />}
          </Card>

          <Card step="3" title={T(isID, "Hitung fitur & inferensi", "Compute features & run inference")}
            subtitle={T(isID, "Fitur pelanggan dihitung dari data yang di-upload (tanggal potong = transaksi terakhir), lalu model churn, aturan CLV, RFM, dan lifecycle yang tersimpan diterapkan ke setiap pelanggan.", "Customer features are computed from the uploaded data, then the stored churn model and CLV/RFM/lifecycle rules are applied.")}>
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={doInfer} busy={busy === "infer"} disabled={!data.transactions || !data.customers}>
                <Cpu size={15} /> {busy === "infer" ? T(isID, "Menghitung…", "Computing…") : T(isID, "Hitung fitur & jalankan inferensi", "Compute & run inference")}
              </Button>
              {!data.transactions && <span className="text-sm text-[#8290A1]">{T(isID, "Upload data dulu.", "Upload data first.")}</span>}
            </div>
            {detail?.inference && <InferenceSummary inf={detail.inference} isID={isID} />}
            {detail?.inference && <ResultsTable companyId={companyId} isID={isID} refreshKey={resultsKey} />}
          </Card>

          <Card title={T(isID, "Riwayat upload & aktivitas", "Upload history & activity")}>
            <ul className="max-h-64 space-y-1 overflow-auto text-sm">
              {(detail?.audit || []).map((a, i) => (
                <li key={i} className="flex gap-3 border-b border-[#F0F3F7] py-1">
                  <History size={14} className="mt-0.5 shrink-0 text-[#8290A1]" />
                  <span className="w-40 shrink-0 font-mono text-xs text-[#5A6B80]">{a.at}</span>
                  <span className="w-48 shrink-0 font-semibold text-[#011D3F]">{a.action}</span>
                  <span className="truncate text-[#5A6B80]">{a.actor} · {a.detail?.label || a.detail?.name || ""}</span>
                </li>
              ))}
            </ul>
          </Card>
        </>
      ) : (
        status?.available && (
          <Notice>
            <Building2 size={14} className="mr-1 inline" />
            {T(isID, "Mulai dengan membuat perusahaan, lalu upload datanya.", "Start by creating a company.")}
          </Notice>
        )
      )}
    </div>
  );
}

function UploadReport({ report, isID }) {
  return (
    <div className="mt-4 overflow-x-auto">
      <p className="mb-2 text-sm text-[#5A6B80]">
        {T(isID, "Laporan validasi terakhir", "Last validation report")}: <b>{report.label || "—"}</b> · {report.at} ·{" "}
        <span className={report.status === "ACCEPTED" ? "text-emerald-700" : "text-red-700"}>{report.status}</span>
      </p>
      <table className="w-full text-left text-sm">
        <thead className="bg-[#F7F8FC] text-xs text-[#5A6B80]">
          <tr>
            <th className="px-3 py-2">File</th>
            <th className="px-3 py-2">{T(isID, "Baris di file", "Rows in file")}</th>
            <th className="px-3 py-2">{T(isID, "Masuk", "Accepted")}</th>
            <th className="px-3 py-2">{T(isID, "Dibuang (alasan)", "Removed (reason)")}</th>
          </tr>
        </thead>
        <tbody>
          {Object.values(report.tables || {}).map((t) => (
            <tr key={t.table} className="border-t border-[#F0F3F7]">
              <td className="px-3 py-2 font-semibold">{t.file || t.table}</td>
              <td className="px-3 py-2">{fmt(t.received, isID)}</td>
              <td className="px-3 py-2">{fmt(t.accepted, isID)}</td>
              <td className="px-3 py-2 text-xs text-[#5A6B80]">
                {t.error ||
                  (Object.keys(t.removed || {}).length
                    ? Object.entries(t.removed).map(([r, n]) => `${r}: ${fmt(n, isID)}`).join(" · ")
                    : "—")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const BAND_STYLE = {
  VERY_HIGH: "bg-red-100 text-red-700",
  HIGH: "bg-orange-100 text-orange-700",
  MEDIUM: "bg-yellow-100 text-yellow-800",
  LOW: "bg-emerald-100 text-emerald-700",
};
const rupiah = (v, isID) => (v === null || v === undefined ? "—" : "Rp " + fmt(Math.round(v), isID));
const pct = (v) => (v === null || v === undefined ? "—" : `${(Number(v) * 100).toFixed(1).replace(".", ",")}%`);

function Chips({ title, data = {}, order }) {
  const keys = order ? order.filter((k) => data[k] !== undefined) : Object.keys(data);
  return (
    <div className="rounded-md border border-[#E3E8EF] p-3">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-[#8290A1]">{title}</p>
      <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
        {keys.map((k) => (
          <span key={k} className={`rounded px-2 py-0.5 ${BAND_STYLE[k] || "bg-[#F2F5F9] text-[#011D3F]"}`}>
            {k}: <b>{data[k]}</b>
          </span>
        ))}
      </div>
    </div>
  );
}

function InferenceSummary({ inf, isID }) {
  return (
    <div className="mt-4 space-y-3">
      {inf.stale && (
        <Notice tone="warn">
          <AlertTriangle size={14} className="mr-1 inline" />
          {T(isID, "Hasil ini sudah usang karena ada data baru di-upload. Jalankan inferensi lagi.", "Results are stale. Run inference again.")}
        </Notice>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label={T(isID, "Tanggal potong (data s.d.)", "Cut-off")} value={inf.cutoff} />
        <Stat label={T(isID, "Prediksi churn untuk", "Churn window")} value={inf.prediction_window} />
        <Stat label={T(isID, "Pelanggan diskor churn", "Churn-scored")} value={`${fmt(inf.churn_scored, isID)} / ${fmt(inf.customers, isID)}`} />
        <Stat label={T(isID, "Rata-rata peluang churn", "Average churn score")} value={pct(inf.avg_churn_score)} />
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <Chips title={T(isID, "Risiko churn", "Churn band")} data={inf.churn_bands} order={["VERY_HIGH", "HIGH", "MEDIUM", "LOW"]} />
        <Chips title={T(isID, "Tier CLV", "CLV tier")} data={inf.clv_tiers} order={["PLATINUM", "GOLD", "SILVER", "BRONZE", "INSUFFICIENT_HISTORY", "NO_TRANSACTION"]} />
        <Chips title={T(isID, "Segmen RFM", "RFM segment")} data={inf.rfm_segments} />
        <Chips title="Lifecycle" data={inf.lifecycle} order={["NEW", "ACTIVE", "REACTIVATED", "AT_RISK", "LAPSED"]} />
      </div>
      <p className="text-xs text-[#8290A1]">
        {T(isID, "Model & aturan", "Models & rules")}: {Object.entries(inf.models || {}).map(([k, v]) => `${k} ${v}`).join(" · ")} · {T(isID, "dihitung", "computed")} {inf.at} ({inf.seconds} s)
      </p>
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="rounded-md border border-[#E3E8EF] p-3">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-[#8290A1]">{label}</p>
      <p className="mt-1 text-sm font-semibold text-[#011D3F]">{value}</p>
    </div>
  );
}

const PAGE = 25;

function ResultsTable({ companyId, isID, refreshKey }) {
  const [filters, setFilters] = useState({ q: "", churn_band: "", value_tier: "", rfm_segment: "", lifecycle: "", sort: "churn" });
  const [offset, setOffset] = useState(0);
  const [res, setRes] = useState(null);
  const [open, setOpen] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancel = false;
    const id = setTimeout(async () => {
      setLoading(true);
      try {
        const r = await getApiResponse(`/api/platform/companies/${companyId}/results`, { ...filters, limit: PAGE, offset });
        if (!cancel) setRes(r.data);
      } finally {
        if (!cancel) setLoading(false);
      }
    }, 200);
    return () => {
      cancel = true;
      clearTimeout(id);
    };
  }, [companyId, filters, offset, refreshKey]);

  const setF = (patch) => {
    setOffset(0);
    setFilters((f) => ({ ...f, ...patch }));
  };
  const toggle = (key, v) => {
    const cur = filters[key] ? filters[key].split(",") : [];
    setF({ [key]: (cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v]).join(",") });
  };
  const facetRow = (key, label, order) => {
    const data = res?.facets?.[key] || {};
    const keys = order ? order.filter((k) => data[k] !== undefined) : Object.keys(data);
    const on = filters[key] ? filters[key].split(",") : [];
    return (
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="w-24 shrink-0 font-semibold text-[#5A6B80]">{label}</span>
        {keys.map((k) => (
          <button key={k} type="button" onClick={() => toggle(key, k)}
            className={`rounded-full border px-2.5 py-0.5 font-semibold ${on.includes(k) ? "border-[#0868B2] bg-[#0868B2] text-white" : "border-[#DCE3EC] bg-white text-[#011D3F]"}`}>
            {k} <span className="opacity-70">{data[k]}</span>
          </button>
        ))}
      </div>
    );
  };

  return (
    <div className="mt-5 space-y-3">
      <h3 className="font-semibold text-[#011D3F]">{T(isID, "Hasil per pelanggan", "Results per customer")}</h3>
      <div className="flex flex-wrap gap-2">
        <div className="relative">
          <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#8290A1]" />
          <input value={filters.q} onChange={(e) => setF({ q: e.target.value })} placeholder={T(isID, "Cari nama / ID", "Search")}
            className="rounded-md border border-[#DCE3EC] py-1.5 pl-8 pr-3 text-sm" />
        </div>
        <select value={filters.sort} onChange={(e) => setF({ sort: e.target.value })} className="rounded-md border border-[#DCE3EC] px-2 py-1.5 text-sm">
          <option value="churn">{T(isID, "Urut: peluang churn", "Sort: churn")}</option>
          <option value="clv">{T(isID, "Urut: CLV terbesar", "Sort: CLV")}</option>
          <option value="rfm">{T(isID, "Urut: kode RFM", "Sort: RFM")}</option>
          <option value="recency">{T(isID, "Urut: paling baru belanja", "Sort: recency")}</option>
          <option value="name">{T(isID, "Urut: nama", "Sort: name")}</option>
        </select>
      </div>
      {facetRow("churn_band", T(isID, "Churn", "Churn"), ["VERY_HIGH", "HIGH", "MEDIUM", "LOW"])}
      {facetRow("value_tier", "CLV", ["PLATINUM", "GOLD", "SILVER", "BRONZE", "INSUFFICIENT_HISTORY", "NO_TRANSACTION"])}
      {facetRow("rfm_segment", "RFM")}
      {facetRow("lifecycle", "Lifecycle", ["NEW", "ACTIVE", "REACTIVATED", "AT_RISK", "LAPSED"])}
      <div className="overflow-x-auto rounded-md border border-[#E3E8EF]">
        <table className="w-full text-left text-sm">
          <thead className="bg-[#F7F8FC] text-xs text-[#5A6B80]">
            <tr>
              <th className="w-6 px-2 py-2"></th>
              <th className="px-3 py-2">{T(isID, "Pelanggan", "Customer")}</th>
              <th className="px-3 py-2">Lifecycle</th>
              <th className="px-3 py-2">{T(isID, "Terakhir belanja", "Recency")}</th>
              <th className="px-3 py-2">{T(isID, "Trx / belanja 12 bln", "Freq / spend 12m")}</th>
              <th className="px-3 py-2">{T(isID, "Peluang churn", "Churn")}</th>
              <th className="px-3 py-2">CLV</th>
              <th className="px-3 py-2">RFM (R-F-M, maks 5-5-5)</th>
            </tr>
          </thead>
          <tbody>
            {(res?.rows || []).map((r) => (
              <ResultRow key={r.customer_id} r={r} isID={isID} open={open === r.customer_id} onToggle={() => setOpen(open === r.customer_id ? null : r.customer_id)} />
            ))}
            {res && res.rows.length === 0 && (
              <tr><td colSpan={8} className="px-3 py-5 text-center text-[#8290A1]">{T(isID, "Tidak ada yang cocok.", "No match.")}</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between text-sm">
        <span className="text-[#5A6B80]">{loading && <Loader2 size={13} className="mr-1 inline animate-spin" />}{fmt(res?.total, isID)} {T(isID, "pelanggan", "customers")}</span>
        <div className="flex gap-3">
          <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="font-semibold text-[#0868B2] disabled:text-[#C0C8D4]">← {T(isID, "Sebelumnya", "Prev")}</button>
          <button type="button" disabled={!res || offset + PAGE >= res.total} onClick={() => setOffset(offset + PAGE)} className="font-semibold text-[#0868B2] disabled:text-[#C0C8D4]">{T(isID, "Berikutnya", "Next")} →</button>
        </div>
      </div>
    </div>
  );
}

function ResultRow({ r, isID, open, onToggle }) {
  const notScored = { NOT_SCORED_NO_TRANSACTION: T(isID, "belum pernah belanja", "no purchase"), NOT_SCORED_LAPSED: T(isID, "> 180 hari tidak belanja", "lapsed > 180 days") };
  return (
    <>
      <tr className="cursor-pointer border-t border-[#F0F3F7] hover:bg-[#FAFBFD]" onClick={onToggle}>
        <td className="px-2 py-2 text-[#8290A1]">{open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</td>
        <td className="px-3 py-2">
          <div className="font-semibold text-[#011D3F]">{r.full_name || r.customer_id}</div>
          <div className="font-mono text-[11px] text-[#8290A1]">{r.customer_id}{r.city ? ` · ${r.city}` : ""}</div>
        </td>
        <td className="px-3 py-2 text-xs font-semibold">{r.lifecycle}</td>
        <td className="px-3 py-2">{r.recency === null ? "—" : `${fmt(r.recency, isID)} ${T(isID, "hari", "days")}`}</td>
        <td className="px-3 py-2">{fmt(r.frequency, isID)} · {rupiah(r.monetary, isID)}</td>
        <td className="px-3 py-2">
          {r.churn_score === null ? (
            <span className="text-xs text-[#8290A1]">{T(isID, "Tidak diskor", "Not scored")}: {notScored[r.churn_status] || r.churn_status}</span>
          ) : (
            <span className="inline-flex items-center gap-2"><b>{pct(r.churn_score)}</b>
              <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${BAND_STYLE[r.churn_band] || ""}`}>{r.churn_band}</span></span>
          )}
        </td>
        <td className="px-3 py-2">{r.clv_total === null ? <span className="text-xs text-[#8290A1]">{r.value_tier}</span> : <>{rupiah(r.clv_total, isID)} <span className="text-xs text-[#5A6B80]">· {r.value_tier}</span></>}</td>
        <td className="px-3 py-2">{r.rfm_code ? <><b className="font-mono">{r.rfm_code}</b> <span className="text-xs text-[#5A6B80]">· {r.rfm_segment}</span></> : <span className="text-xs text-[#8290A1]">{r.rfm_status}</span>}</td>
      </tr>
      {open && (
        <tr className="bg-[#FAFBFD]">
          <td></td>
          <td colSpan={7} className="px-3 pb-3 pt-1 text-sm">
            <div className="grid gap-3 md:grid-cols-3">
              <div>
                <p className="text-xs font-semibold text-[#5A6B80]">{T(isID, "3 alasan churn (dari model)", "Top 3 churn reasons")}</p>
                {r.churn_reason_1 ? <ol className="ml-4 list-decimal">{[r.churn_reason_1, r.churn_reason_2, r.churn_reason_3].filter(Boolean).map((x) => <li key={x}>{x}</li>)}</ol> : <p className="text-[#8290A1]">—</p>}
              </div>
              <div>
                <p className="text-xs font-semibold text-[#5A6B80]">{T(isID, "Fitur yang dihitung", "Computed features")}</p>
                <p>Tenure {fmt(r.tenure_days, isID)} {T(isID, "hari", "days")} · {T(isID, "rata-rata jarak belanja", "avg gap")} {fmt(Math.round(r.avg_days_between_trx), isID)} {T(isID, "hari", "days")}</p>
                <p>{T(isID, "Produk/layanan berbeda", "Unique items")} {fmt(r.unique_products, isID)} · AOV {rupiah(r.avg_order_value, isID)}</p>
              </div>
              <div>
                <p className="text-xs font-semibold text-[#5A6B80]">CLV & RFM</p>
                <p>{T(isID, "Historis", "Historical")} {rupiah(r.historical_value, isID)} + {T(isID, "12 bulan ke depan", "next 12m")} {rupiah(r.forward_value, isID)}</p>
                {r.rfm_code && <p>R {r.R} · F {r.F} · M {r.M} {T(isID, "(masing-masing dari 5)", "(each out of 5)")}</p>}
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
