import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Cpu,
  Download,
  History,
  Loader2,
  Lock,
  PlayCircle,
  Plus,
  RotateCcw,
  Save,
  Search,
  Upload,
} from "lucide-react";
import { getApiResponse, postApi, uploadFiles } from "../services/api";

// Menu Admin: upload data (format baru 5 CSV), inferensi atau retrain, pengaturan aturan, hasil.
const COMPANY_KEY = "vteki-admin-company";
const FILE_TABLES = ["customers", "products", "transactions", "transaction_items", "complaints"];
const REQUIRED = ["customers", "transactions"];
const TARGETS = [
  { key: "churn", id: "Churn", desc: "Peluang pelanggan berhenti belanja" },
  { key: "purchase", id: "Purchase", desc: "Peluang belanja lagi dalam jendela purchase" },
  { key: "upsell", id: "Upsell", desc: "Peluang belanja naik dibanding periode sebelumnya" },
];
const BAND_STYLE = {
  VERY_HIGH: "bg-red-100 text-red-700",
  HIGH: "bg-orange-100 text-orange-700",
  MEDIUM: "bg-yellow-100 text-yellow-800",
  LOW: "bg-emerald-100 text-emerald-700",
};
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
const num = (v, isID, d = 0) =>
  v === null || v === undefined || v === "" || !Number.isFinite(Number(v))
    ? "—"
    : new Intl.NumberFormat(isID ? "id-ID" : "en-US", { maximumFractionDigits: d }).format(Number(v));
const pct = (v, isID) =>
  v === null || v === undefined || !Number.isFinite(Number(v))
    ? "—"
    : new Intl.NumberFormat(isID ? "id-ID" : "en-US", { style: "percent", maximumFractionDigits: 0 }).format(Number(v));
const rp = (v, isID) => (v === null || v === undefined || !Number.isFinite(Number(v)) ? "—" : "Rp " + num(v, isID));

function downloadTemplate(name, columns) {
  const url = URL.createObjectURL(new Blob([columns.join(",") + "\n"], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function Card({ step, title, subtitle, children, right }) {
  return (
    <section className="rounded-lg border border-[#E3E8EF] bg-white p-5">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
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
        {right}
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

function Button({ children, busy, disabled, onClick, variant = "primary" }) {
  const style =
    variant === "primary"
      ? "bg-[#011D3F] text-white hover:bg-[#0B2E5C]"
      : "border border-[#DCE3EC] bg-white text-[#011D3F] hover:bg-[#F7F8FC]";
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled || busy}
      className={`inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${style}`}
    >
      {busy && <Loader2 size={15} className="animate-spin" />}
      {children}
    </button>
  );
}

function Stat({ label, value, sub }) {
  return (
    <div className="rounded-md border border-[#E3E8EF] p-3">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-[#8290A1]">{label}</p>
      <p className="mt-1 text-sm font-semibold text-[#011D3F]">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-[#5A6B80]">{sub}</p>}
    </div>
  );
}

// ------------------------------------------------------------------ halaman utama

export default function AdminPlatform({ language, section = "data", onNavigate }) {
  const isID = language !== "English";
  const [status, setStatus] = useState(null);
  const [companies, setCompanies] = useState([]);
  const [companyId, setCompanyId] = useState(loadCompany());
  const [detail, setDetail] = useState(null);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState("");
  const [active, setActive] = useState(null);
  const refreshActive = useCallback(async () => {
    try {
      const res = await getApiResponse("/api/admin/active");
      setActive(res.data || null);
    } catch {
      setActive(null);
    }
  }, []);

  const refreshCompanies = useCallback(async () => {
    const res = await getApiResponse("/api/admin/companies");
    setCompanies(res.data || []);
    return res.data || [];
  }, []);

  const refreshDetail = useCallback(async (id) => {
    if (!id) return setDetail(null);
    try {
      const res = await getApiResponse(`/api/admin/companies/${id}`);
      setDetail(res.data);
    } catch (e) {
      setDetail(null);
      setMessage({ tone: "error", text: e.message });
    }
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const st = await getApiResponse("/api/admin/status");
        setStatus(st.data);
        if (!st.data?.available) return;
        const list = await refreshCompanies();
        await refreshActive();
        if (!list.find((c) => c.company_id === companyId)) setCompanyId(list[0]?.company_id || "");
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
    if (status?.readonly) {
      setMessage({ tone: "warn", text: status.readonly_message || T(isID, "Versi online hanya untuk melihat hasil.", "The online version is read-only.") });
      return null;
    }
    setBusy(key);
    setMessage(null);
    try {
      const out = await fn();
      if (okText) setMessage({ tone: "ok", text: okText });
      return out;
    } catch (e) {
      setMessage({ tone: "error", text: e.message });
      return null;
    } finally {
      setBusy("");
    }
  };

  const titles = {
    data: T(isID, "Data & Model (Admin)", "Data & Model (Admin)"),
    rules: T(isID, "Pengaturan Aturan", "Rule Settings"),
    results: T(isID, "Hasil Pelanggan (Admin)", "Customer Results (Admin)"),
  };

  if (status && !status.available) {
    return (
      <div className="space-y-4 p-6">
        <h1 className="text-2xl font-semibold text-[#011D3F]">{titles[section]}</h1>
        <Notice tone="warn">
          {T(isID, "Menu Admin belum bisa dipakai.", "The Admin menu is not available.")}
          <div className="mt-1 text-xs opacity-80">{status.reason}</div>
        </Notice>
      </div>
    );
  }

  return (
    <div className="space-y-5 p-6">
      <header className="rounded-lg border border-[#E3E8EF] bg-gradient-to-r from-[#F2F8FE] to-white p-5">
        <p className="text-xs font-semibold tracking-widest text-[#0868B2]">ADMIN</p>
        <h1 className="mt-1 text-2xl font-semibold text-[#011D3F]">{titles[section]}</h1>
        <p className="mt-1 text-sm text-[#5A6B80]">
          {section === "data" &&
            T(isID, "Alurnya: 1) upload data → 2) jalankan inferensi, atau latih ulang dulu lalu aktifkan model baru → 3) cek ringkasan → 4) tampilkan di dashboard CRM, Marketing, dan Sales.", "Flow: 1) upload → 2) run inference, or retrain and activate a new model first → 3) review the summary → 4) show it in the CRM, Marketing and Sales dashboards.")}
          {section === "rules" &&
            T(isID, "Atur definisi dan aturan per perusahaan. Nilai bawaan = aturan lama. Mengubah definisi label (jumlah hari churn, purchase, upsell) mewajibkan latih ulang; aturan lain cukup inferensi ulang.", "Rules per company. Defaults = previous rules.")}
          {section === "results" &&
            T(isID, "Skor churn (+3 alasan), purchase, upsell, RFM, lifecycle, CLV, dan NBA per pelanggan dari inferensi terakhir.", "Per-customer scores from the latest inference.")}
        </p>
        <CompanyPicker isID={isID} companies={companies} companyId={companyId} setCompanyId={setCompanyId}
          busy={busy} run={run} refreshCompanies={refreshCompanies} detail={detail} />
        <div className={`mt-3 rounded-md border px-3 py-2 text-sm ${active ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-[#E3E8EF] bg-white text-[#5A6B80]"}`}>
          {active
            ? <>{T(isID, "Dashboard CRM, Marketing, dan Sales sekarang menampilkan", "Dashboards now show")} <b>{active.company_name}</b> ({T(isID, "data s.d.", "data until")} {active.cutoff}, {T(isID, "diperbarui", "updated")} {active.built_at}).</>
            : T(isID, "Dashboard CRM, Marketing, dan Sales masih memakai data contoh (hasil.duckdb). Jalankan inferensi lalu klik \"Jadikan perusahaan aktif\".", "Dashboards still use the sample data.")}
        </div>
      </header>

      {status?.readonly && (
        <Notice tone="warn">
          <Lock size={14} className="mr-1 inline" />
          <b>{T(isID, "Versi online (baca saja).", "Online version (read-only).")}</b>{" "}
          {T(isID, "Data dan hasil di bawah adalah hasil proses terakhir dari aplikasi lokal. Upload data, inferensi, retrain, dan perubahan aturan dilakukan di aplikasi lokal (START_VTEKI.bat), lalu di-deploy ulang ke Vercel.", "Results below come from the local app; uploads, inference, retraining and rule changes are done locally and redeployed.")}
        </Notice>
      )}
      {message && <Notice tone={message.tone}>{message.text}</Notice>}

      {!companyId && status?.available && (
        <Notice>
          <Building2 size={14} className="mr-1 inline" />
          {T(isID, "Buat perusahaan dulu, lalu upload datanya.", "Create a company first.")}
        </Notice>
      )}

      {companyId && section === "data" && (
        <DataSection isID={isID} companyId={companyId} detail={detail} status={status} busy={busy} run={run} active={active}
          refresh={async () => { await refreshDetail(companyId); await refreshCompanies(); await refreshActive(); }} onNavigate={onNavigate} />
      )}
      {companyId && section === "rules" && (
        <RulesSection isID={isID} companyId={companyId} busy={busy} run={run} refresh={() => refreshDetail(companyId)} />
      )}
      {companyId && section === "results" && <ResultsSection isID={isID} companyId={companyId} onNavigate={onNavigate} />}
    </div>
  );
}

function CompanyPicker({ isID, companies, companyId, setCompanyId, busy, run, refreshCompanies, detail }) {
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("");
  const create = () =>
    run(
      "create",
      async () => {
        const res = await postApi("/api/admin/companies", { name, industry });
        await refreshCompanies();
        setCompanyId(res.data.company_id);
        setName("");
        setIndustry("");
      },
      T(isID, "Perusahaan dibuat. Lanjut upload data.", "Company created."),
    );
  return (
    <div className="mt-4 flex flex-wrap items-end gap-3">
      <div>
        <label className="text-xs font-semibold text-[#5A6B80]">{T(isID, "Perusahaan", "Company")}</label>
        <select value={companyId} onChange={(e) => setCompanyId(e.target.value)}
          className="mt-1 block w-72 rounded-md border border-[#DCE3EC] bg-white px-3 py-2 text-sm">
          <option value="">{T(isID, "— belum ada —", "— none —")}</option>
          {companies.map((c) => (
            <option key={c.company_id} value={c.company_id}>{c.name}{c.industry ? ` · ${c.industry}` : ""}</option>
          ))}
        </select>
      </div>
      <div className="flex flex-wrap gap-2">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder={T(isID, "Nama perusahaan baru", "New company name")}
          className="w-56 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
        <input value={industry} onChange={(e) => setIndustry(e.target.value)} placeholder={T(isID, "Industri", "Industry")}
          className="w-36 rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
        <Button onClick={create} busy={busy === "create"} disabled={name.trim().length < 2}>
          <Plus size={15} /> {T(isID, "Buat", "Create")}
        </Button>
      </div>
      {detail?.data?.period && (
        <span className="text-sm text-[#5A6B80]">
          {T(isID, "Periode data", "Data period")}: <b>{detail.data.period[0]}</b> s.d. <b>{detail.data.period[1]}</b>
        </span>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ data, model, inferensi

function DataSection({ isID, companyId, detail, status, busy, run, refresh, onNavigate, active }) {
  const [files, setFiles] = useState({});
  const [label, setLabel] = useState("");
  const [lastUpload, setLastUpload] = useState(null);
  const [targets, setTargets] = useState(TARGETS.map((t) => t.key));
  const [algos, setAlgos] = useState(Object.keys(status?.algorithms || { logistic_regression: 1, lightgbm: 1, xgboost: 1 }));
  const [lastTrain, setLastTrain] = useState(null);
  const contract = status?.contract || {};
  const data = detail?.data || {};
  const ms = detail?.model_status || {};
  const inference = detail?.inference;
  const models = detail?.models || [];

  useEffect(() => {
    setLastUpload(null);
    setLastTrain(null);
  }, [companyId]);

  const doUpload = () =>
    run(
      "upload",
      async () => {
        const fd = new FormData();
        fd.append("label", label);
        Object.entries(files).forEach(([k, f]) => f && fd.append(k, f));
        const res = await uploadFiles(`/api/admin/companies/${companyId}/upload`, fd);
        setLastUpload(res.data);
        setFiles({});
        setLabel("");
        document.querySelectorAll("input[data-admin-file]").forEach((el) => (el.value = ""));
        await refresh();
      },
      T(isID, "Upload diterima dan divalidasi. Pilih langkah berikutnya: inferensi atau latih ulang.", "Upload accepted."),
    );
  const doInfer = () =>
    run(
      "infer",
      async () => {
        await postApi(`/api/admin/companies/${companyId}/infer`);
        await refresh();
      },
      T(isID, "Inferensi selesai dengan model yang sedang aktif. Lihat ringkasan di langkah 3 dan status dashboard di langkah 4.", "Inference finished with the active models."),
    );
  const doTrain = () =>
    run(
      "train",
      async () => {
        const res = await postApi(`/api/admin/companies/${companyId}/retrain`, { targets, algorithms: algos });
        setLastTrain(res.data);
        await refresh();
      },
      T(isID, "Retrain selesai. Klik \"Aktifkan\" pada model terbaik tiap target, lalu klik \"Jalankan inferensi dengan model baru\".", "Retrain finished. Activate the best model, then run inference."),
    );
  const doActivate = (body, text) =>
    run(
      "activate",
      async () => {
        await postApi(`/api/admin/companies/${companyId}/activate`, body);
        await refresh();
      },
      text,
    );

  const churnOk = ms.churn?.matches_rules !== false;
  const isActive = active?.company_id === companyId;
  const doActivateDashboard = () =>
    run(
      "dash",
      async () => {
        await postApi(`/api/admin/companies/${companyId}/activate-dashboard`);
        await refresh();
      },
      T(isID, "Selesai. Dashboard CRM, Marketing, dan Sales sekarang menampilkan perusahaan ini.", "Dashboards now show this company."),
    );
  const doClearDashboard = () =>
    run(
      "dash",
      async () => {
        await postApi(`/api/admin/active/clear`);
        await refresh();
      },
      T(isID, "Dashboard kembali memakai data contoh.", "Dashboards use the sample data again."),
    );
  // model aktif sekarang vs model yang dipakai inferensi terakhir
  const changedTargets = TARGETS.filter((t) => {
    const now = ms[t.key]?.model?.model_id;
    const used = inference?.models?.[t.key]?.model_id;
    return inference && now && used && now !== used;
  });
  const dashboardFresh = isActive && inference && !inference.stale && changedTargets.length === 0
    && (!active?.inference_at || active.inference_at === inference.at);
  const latestRun = lastTrain?.run_id || models.find((m) => m.status !== "BASELINE")?.run_id;
  const runModels = models.filter((m) => m.run_id === latestRun);

  return (
    <>
      <Card step="1" title={T(isID, "Upload data (format baru, 5 CSV)", "Upload data (5 CSV)")}
        subtitle={T(isID, "Upload berikutnya ditambahkan ke data yang ada (mis. data periode baru). customers dan transactions wajib. Refund ada di transactions.csv sebagai transaction_type = REFUND.", "Later uploads are appended.")}>
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {FILE_TABLES.map((t) => {
            const spec = contract[t] || {};
            return (
              <div key={t} className="rounded-md border border-[#E3E8EF] p-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-[#011D3F]">
                    {t}.csv {REQUIRED.includes(t) && <span className="text-red-600">*</span>}
                  </span>
                  <button type="button" onClick={() => downloadTemplate(`template_${t}.csv`, [...(spec.required || []), ...(spec.optional || [])])}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#0868B2]">
                    <Download size={12} /> template
                  </button>
                </div>
                <p className="mt-1 text-[11px] leading-4 text-[#8290A1]">{T(isID, "Wajib", "Required")}: {(spec.required || []).join(", ")}</p>
                <input data-admin-file type="file" accept=".csv,text/csv" className="mt-2 w-full text-xs"
                  onChange={(e) => setFiles((f) => ({ ...f, [t]: e.target.files?.[0] || null }))} />
                <p className="mt-1 text-[11px] text-[#5A6B80]">{T(isID, "Tersimpan", "Stored")}: {num(data[t]?.rows, isID)} {T(isID, "baris", "rows")}</p>
              </div>
            );
          })}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder={T(isID, "Keterangan, mis. Data Jan 2025 – Jun 2026", "Batch label")}
            className="w-80 max-w-full rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
          <Button onClick={doUpload} busy={busy === "upload"} disabled={!Object.values(files).some(Boolean)}>
            <Upload size={15} /> {T(isID, "Upload & validasi", "Upload & validate")}
          </Button>
        </div>
        {(lastUpload || detail?.uploads?.[0]) && <UploadReport report={lastUpload || detail.uploads[0]} isID={isID} />}
      </Card>

      <Card step="2" title={T(isID, "Pilih: inferensi atau latih ulang", "Choose: inference or retrain")}
        subtitle={T(isID, "Inferensi memakai model yang aktif tiap target. Selama belum ada model hasil retrain yang diaktifkan, dipakai model bawaan (hasil script di New Data/output/batch_1_training).", "Inference uses the active model per target.")}>
        <div className="grid gap-3 md:grid-cols-3">
          {TARGETS.map((t) => {
            const s = ms[t.key];
            const m = s?.model;
            return (
              <div key={t.key} className={`rounded-md border p-3 text-sm ${s && !s.matches_rules ? "border-amber-300 bg-amber-50" : "border-[#E3E8EF]"}`}>
                <p className="font-semibold text-[#011D3F]">{t.id}</p>
                <p className="text-xs text-[#5A6B80]">{t.desc}</p>
                {m ? (
                  <div className="mt-2 space-y-0.5 text-xs">
                    <p>
                      <span className={`rounded px-1.5 py-0.5 font-semibold ${m.status === "BASELINE" ? "bg-[#EEF2F7] text-[#5A6B80]" : "bg-emerald-100 text-emerald-800"}`}>
                        {m.status === "BASELINE" ? T(isID, "MODEL BAWAAN", "BASELINE") : "ACTIVE"}
                      </span>{" "}
                      <b>{m.algorithm_label}</b>
                    </p>
                    <p className="font-mono text-[11px] text-[#8290A1]">{m.model_id}</p>
                    <p className="text-[#5A6B80]">{T(isID, "Definisi", "Labels")}: {Object.entries(m.labels || {}).map(([k, v]) => `${k}=${v}`).join(", ")}</p>
                    {m.valid_auc && <p className="text-[#5A6B80]">AUC {T(isID, "validasi", "valid")}: {num(m.valid_auc, isID, 3)}</p>}
                    {m.status !== "BASELINE" && (
                      <button type="button" className="mt-1 text-[11px] font-semibold text-[#0868B2]"
                        onClick={() => doActivate({ target: t.key }, T(isID, `${t.id}: kembali memakai model bawaan.`, "Back to baseline."))}>
                        <RotateCcw size={11} className="mr-1 inline" />{T(isID, "Kembali ke model bawaan", "Use baseline")}
                      </button>
                    )}
                  </div>
                ) : <p className="mt-2 text-xs text-[#8290A1]">—</p>}
                {s && !s.matches_rules && (
                  <p className="mt-2 text-xs font-semibold text-amber-800"><AlertTriangle size={12} className="mr-1 inline" />{T(isID, "Definisi diubah: wajib latih ulang target ini.", "Labels changed: retrain required.")}</p>
                )}
              </div>
            );
          })}
        </div>

        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <div className="rounded-md border border-[#C9DDF2] bg-[#F7FBFF] p-4">
            <p className="font-semibold text-[#011D3F]">A. {T(isID, "Jalankan inferensi (pakai model aktif)", "Run inference (active models)")}</p>
            <p className="mt-1 text-xs text-[#5A6B80]">{T(isID, "Menghitung skor semua pelanggan dengan model yang sedang aktif di atas: model bawaan, atau model hasil retrain yang sudah diaktifkan. Dipakai setelah upload data baru, setelah mengubah aturan, atau setelah mengaktifkan model hasil retrain.", "Scores all customers with the models currently active above (baseline or an activated retrained model).")}</p>
            <ul className="mt-2 space-y-0.5 text-xs">
              {TARGETS.map((t) => {
                const m = ms[t.key]?.model;
                return (
                  <li key={t.key} className="flex items-center gap-1.5">
                    <span className="w-20 shrink-0 text-[#5A6B80]">{t.id}</span>
                    {m ? (
                      <>
                        <b className="text-[#011D3F]">{m.algorithm_label}</b>
                        <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${m.status === "BASELINE" ? "bg-[#EEF2F7] text-[#5A6B80]" : "bg-emerald-100 text-emerald-800"}`}>
                          {m.status === "BASELINE" ? T(isID, "model bawaan", "baseline") : T(isID, "hasil retrain", "retrained")}
                        </span>
                      </>
                    ) : <span className="text-[#8290A1]">—</span>}
                  </li>
                );
              })}
            </ul>
            <div className="mt-3">
              <Button onClick={doInfer} busy={busy === "infer"} disabled={!data.transactions || !churnOk}>
                <PlayCircle size={15} /> {T(isID, "Jalankan inferensi", "Run inference")}
              </Button>
              {!churnOk && <p className="mt-2 text-xs text-amber-800">{T(isID, "Dinonaktifkan: model churn tidak sesuai definisi terbaru. Latih ulang churn dulu.", "Disabled until churn is retrained.")}</p>}
            </div>
          </div>
          <div className="rounded-md border border-[#E3E8EF] p-4">
            <p className="font-semibold text-[#011D3F]">B. {T(isID, "Latih ulang (retrain)", "Retrain")}</p>
            <p className="mt-1 text-xs text-[#5A6B80]">{T(isID, "Untuk data yang sudah banyak bertambah, performa turun, atau definisi diubah. 3 algoritma dibandingkan; data dibagi berdasarkan waktu (snapshot lama = latih, berikutnya = validasi, terakhir = uji).", "Compare 3 algorithms with a time-based split.")}</p>
            <div className="mt-2 flex flex-wrap gap-3 text-sm">
              {TARGETS.map((t) => (
                <label key={t.key} className="inline-flex items-center gap-1.5">
                  <input type="checkbox" checked={targets.includes(t.key)}
                    onChange={(e) => setTargets((a) => (e.target.checked ? [...a, t.key] : a.filter((x) => x !== t.key)))} />
                  {t.id}
                </label>
              ))}
            </div>
            <div className="mt-1 flex flex-wrap gap-3 text-xs text-[#5A6B80]">
              {Object.entries(status?.algorithms || {}).map(([k, v]) => (
                <label key={k} className="inline-flex items-center gap-1.5">
                  <input type="checkbox" checked={algos.includes(k)}
                    onChange={(e) => setAlgos((a) => (e.target.checked ? [...a, k] : a.filter((x) => x !== k)))} />
                  {v}
                </label>
              ))}
            </div>
            <div className="mt-3">
              <Button onClick={doTrain} busy={busy === "train"} disabled={!data.transactions || !targets.length || !algos.length} variant="secondary">
                <Cpu size={15} /> {busy === "train" ? T(isID, "Melatih… (1–3 menit)", "Training…") : T(isID, "Latih ulang", "Retrain")}
              </Button>
            </div>
          </div>
        </div>

        {lastTrain?.targets && Object.entries(lastTrain.targets).filter(([, v]) => v.skipped).map(([k, v]) => (
          <div key={k} className="mt-3"><Notice tone="warn"><b>{k}</b>: {v.reason}</Notice></div>
        ))}
        {changedTargets.length > 0 && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            <span>
              <AlertTriangle size={14} className="mr-1 inline" />
              {T(isID, "Model aktif untuk", "Active model changed for")} <b>{changedTargets.map((t) => t.id).join(", ")}</b>{" "}
              {T(isID, "sudah berganti, tetapi skor pelanggan masih dari model sebelumnya.", "but customer scores still come from the previous model.")}
            </span>
            <Button onClick={doInfer} busy={busy === "infer"} disabled={!churnOk}>
              <PlayCircle size={15} /> {T(isID, "Jalankan inferensi dengan model baru", "Run inference with the new model")}
            </Button>
          </div>
        )}
        {runModels.length > 0 && (
          <div className="mt-4 space-y-4">
            {TARGETS.filter((t) => runModels.some((m) => m.task === t.key)).map((t) => (
              <TrainTable key={t.key} title={t.id} models={runModels.filter((m) => m.task === t.key)} isID={isID}
                busy={busy} info={lastTrain?.targets?.[t.key]}
                onActivate={(id) => doActivate({ model_id: id }, T(isID, `${id} sekarang aktif. Skor pelanggan belum berubah sampai inferensi dijalankan lagi.`, `${id} is ACTIVE. Run inference to update scores.`))} />
            ))}
          </div>
        )}
      </Card>

      <Card step="3" title={T(isID, "Ringkasan inferensi terakhir", "Latest inference")}
        right={inference && <Button variant="secondary" onClick={() => onNavigate?.("Hasil Pelanggan (Admin)")}>{T(isID, "Lihat hasil per pelanggan →", "See results →")}</Button>}>
        {inference ? <InferenceSummary inf={inference} isID={isID} /> : <p className="text-sm text-[#8290A1]">{T(isID, "Belum ada inferensi.", "No inference yet.")}</p>}
      </Card>

      <Card step="4" title={T(isID, "Tampilkan di dashboard CRM, Marketing, dan Sales", "Show in the CRM, Marketing and Sales dashboards")}
        subtitle={T(isID, "Semua halaman dashboard (overview, segmentasi, churn, CLV, propensity, NBA, penjualan, cabang, dll.) akan membaca data dan hasil inferensi perusahaan ini. Setelah inferensi berikutnya, dashboard ikut diperbarui otomatis.", "All dashboard pages will read this company's data and results.")}>
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={doActivateDashboard} busy={busy === "dash"} disabled={!inference || inference.stale}>
            <CheckCircle2 size={15} /> {isActive ? T(isID, "Perbarui dashboard", "Refresh dashboards") : T(isID, "Jadikan perusahaan aktif", "Make active company")}
          </Button>
          {active && (
            <Button variant="secondary" onClick={doClearDashboard} busy={busy === "dash"}>
              <RotateCcw size={15} /> {T(isID, "Kembali ke data contoh", "Back to sample data")}
            </Button>
          )}
          {isActive && <span className="text-sm font-semibold text-emerald-700">{T(isID, "Perusahaan ini sedang aktif di dashboard.", "This company is active.")}</span>}
          {(!inference || inference.stale) && <span className="text-xs text-[#8290A1]">{T(isID, "Jalankan inferensi dulu.", "Run inference first.")}</span>}
        </div>
        {dashboardFresh ? (
          <div className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 p-4">
            <p className="flex items-center gap-2 font-semibold text-emerald-800">
              <CheckCircle2 size={18} /> {T(isID, "Data siap digunakan", "Data is ready")}
            </p>
            <p className="mt-1 text-sm text-emerald-900">
              {T(isID, "Hasil analisis", "Results for")} <b>{active?.company_name}</b> ({T(isID, "data sampai", "data up to")} {active?.cutoff}) {T(isID, "sudah tampil di dashboard CRM, Marketing, dan Sales.", "are now shown in the CRM, Marketing and Sales dashboards.")}
            </p>
            <p className="mt-1 text-xs text-emerald-800">
              {T(isID, "Tim terkait cukup login dengan akun masing-masing (atau refresh halaman bila sedang terbuka) untuk melihat hasil terbaru.", "Each team just signs in with its own account (or refreshes the page) to see the latest results.")}
            </p>
            <div className="mt-3 rounded-md bg-white/70 p-3">
              <p className="text-xs font-semibold text-emerald-900">{T(isID, "Langkah berikutnya untuk tiap tim (bisa berjalan bersamaan):", "Next steps for each team (in parallel):")}</p>
              <ul className="mt-1.5 space-y-1 text-xs text-[#172033]">
                <li><b>CRM</b> — {T(isID, "cek pelanggan berisiko & alasannya di Churn Intelligence dan Customers; selesaikan keluhan di Complaint Management.", "review at-risk customers in Churn Intelligence and Customers; resolve complaints.")}</li>
                <li><b>Marketing</b> — {T(isID, "pilih audiens dan susun campaign di Next Best Offer dan Retention Journey; ajukan di Campaign Approval.", "pick audiences and build campaigns in Next Best Offer and Retention Journey; submit in Campaign Approval.")}</li>
                <li><b>Sales</b> — {T(isID, "tindak lanjuti tawaran produk di Sales Opportunities dan RM Call Queue.", "follow up product offers in Sales Opportunities and RM Call Queue.")}</li>
              </ul>
            </div>
          </div>
        ) : isActive && (
          <div className="mt-4"><Notice tone="warn">
            <AlertTriangle size={14} className="mr-1 inline" />
            {T(isID, "Dashboard masih menampilkan hasil lama perusahaan ini. ", "Dashboards still show older results for this company. ")}
            {changedTargets.length ? T(isID, "Model aktif berganti — jalankan inferensi dulu.", "Active model changed — run inference first.")
              : inference?.stale ? T(isID, "Ada data atau aturan baru — jalankan inferensi dulu.", "New data or rules — run inference first.")
              : T(isID, "Klik \"Perbarui dashboard\".", "Click \"Refresh dashboards\".")}
          </Notice></div>
        )}
      </Card>

      <Card title={T(isID, "Riwayat upload data", "Upload history")}
        subtitle={T(isID, "Kapan data diperbarui, siapa yang mengunggah, dan status prosesnya.", "When data was updated, who uploaded it, and its processing status.")}>
        <UploadHistory uploads={detail?.uploads || []} inference={inference} active={isActive ? active : null} isID={isID} />
      </Card>

      <Card title={T(isID, "Jejak aktivitas", "Activity log")}>
        <ul className="max-h-60 space-y-1 overflow-auto text-sm">
          {(detail?.audit || []).map((a, i) => (
            <li key={i} className="flex gap-3 border-b border-[#F0F3F7] py-1">
              <History size={14} className="mt-0.5 shrink-0 text-[#8290A1]" />
              <span className="w-40 shrink-0 font-mono text-xs text-[#5A6B80]">{a.at}</span>
              <span className="w-52 shrink-0 break-words font-semibold text-[#011D3F]">{a.action}</span>
              <span className="truncate text-[#5A6B80]">{a.actor} · {JSON.stringify(a.detail)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function UploadHistory({ uploads, inference, active, isID }) {
  if (!uploads.length) return <p className="text-sm text-[#8290A1]">{T(isID, "Belum ada upload.", "No uploads yet.")}</p>;
  const latestOk = uploads.find((u) => u.status === "ACCEPTED");
  const process = (u) => {
    if (u.status !== "ACCEPTED") return [T(isID, "Ditolak — tidak dipakai", "Rejected — not used"), "text-red-700"];
    if (u !== latestOk) return [T(isID, "Sudah digantikan upload yang lebih baru", "Superseded by a newer upload"), "text-[#8290A1]"];
    if (!inference || inference.at < u.at) return [T(isID, "Menunggu inferensi", "Waiting for inference"), "text-amber-700"];
    if (!active || (active.inference_at && active.inference_at !== inference.at)) return [T(isID, "Sudah diinferensi, belum tampil di dashboard", "Inferred, not yet in dashboards"), "text-amber-700"];
    return [T(isID, "Sudah tampil di dashboard", "Shown in dashboards"), "text-emerald-700"];
  };
  return (
    <div className="overflow-x-auto rounded-md border border-[#E3E8EF]">
      <table className="w-full min-w-[760px] text-left text-sm">
        <thead className="bg-[#F7F8FC] text-xs text-[#5A6B80]">
          <tr>
            <th className="px-3 py-2">{T(isID, "Waktu upload", "Uploaded at")}</th>
            <th className="px-3 py-2">{T(isID, "Diunggah oleh", "Uploaded by")}</th>
            <th className="px-3 py-2">{T(isID, "Keterangan", "Label")}</th>
            <th className="px-3 py-2">{T(isID, "Baris diterima", "Rows accepted")}</th>
            <th className="px-3 py-2">{T(isID, "Validasi", "Validation")}</th>
            <th className="px-3 py-2">{T(isID, "Status proses", "Processing status")}</th>
          </tr>
        </thead>
        <tbody>
          {uploads.map((u, i) => {
            const [text, cls] = process(u);
            const rows = Object.entries(u.tables || {}).map(([t, r]) => `${t} ${num(r.accepted, isID)}`).join(" · ");
            return (
              <tr key={`${u.at}-${i}`} className="border-t border-[#F0F3F7] align-top">
                <td className="whitespace-nowrap px-3 py-2">{fmtStamp(u.at, isID)}</td>
                <td className="px-3 py-2">{u.by || "—"}</td>
                <td className="px-3 py-2">{u.label || "—"}</td>
                <td className="px-3 py-2 text-xs text-[#5A6B80]">{rows || "—"}</td>
                <td className="px-3 py-2">
                  <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${u.status === "ACCEPTED" ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-700"}`}>
                    {u.status === "ACCEPTED" ? T(isID, "Diterima", "Accepted") : T(isID, "Ditolak", "Rejected")}
                  </span>
                </td>
                <td className={`px-3 py-2 text-xs font-semibold ${cls}`}>{text}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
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
            <th className="px-3 py-2">{T(isID, "Baris di file", "Received")}</th>
            <th className="px-3 py-2">{T(isID, "Masuk", "Accepted")}</th>
            <th className="px-3 py-2">{T(isID, "Dibuang (alasan)", "Removed (reason)")}</th>
          </tr>
        </thead>
        <tbody>
          {Object.values(report.tables || {}).map((t) => (
            <tr key={t.table} className="border-t border-[#F0F3F7]">
              <td className="px-3 py-2 font-semibold">{t.table}.csv</td>
              <td className="px-3 py-2">{num(t.received, isID)}</td>
              <td className="px-3 py-2">{num(t.accepted, isID)}</td>
              <td className="px-3 py-2 text-xs text-[#5A6B80]">
                {t.error || (Object.keys(t.removed || {}).length ? Object.entries(t.removed).map(([r, n]) => `${r}: ${num(n, isID)}`).join(" · ") : "—")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TrainTable({ title, models, isID, busy, info, onActivate }) {
  const s = models[0]?.snapshots;
  return (
    <div className="overflow-x-auto">
      <h3 className="text-sm font-semibold text-[#011D3F]">{title}</h3>
      {s && (
        <p className="mb-1 text-xs text-[#5A6B80]">
          {T(isID, "Snapshot latih", "Train")}: {s.train[0]} … {s.train[s.train.length - 1]} ({s.train.length}) · {T(isID, "validasi", "valid")}: {s.valid} · {T(isID, "uji", "test")}: {s.test} ·{" "}
          {T(isID, "baris", "rows")} {num(models[0].rows.train, isID)} / {num(models[0].rows.valid, isID)} / {num(models[0].rows.test, isID)} · {T(isID, "porsi positif", "positive rate")} {pct(models[0].positive_rate, isID)}
        </p>
      )}
      <table className="w-full text-left text-sm">
        <thead className="bg-[#F7F8FC] text-xs text-[#5A6B80]">
          <tr>
            <th className="px-3 py-2">{T(isID, "Algoritma", "Algorithm")}</th>
            <th className="px-3 py-2">AUC {T(isID, "validasi", "valid")}</th>
            <th className="px-3 py-2">AUC {T(isID, "uji", "test")}</th>
            <th className="px-3 py-2">{T(isID, "Definisi", "Labels")}</th>
            <th className="px-3 py-2">Status</th>
            <th className="px-3 py-2"></th>
          </tr>
        </thead>
        <tbody>
          {models.map((m) => (
            <tr key={m.model_id} className={`border-t border-[#F0F3F7] ${m.recommended ? "bg-emerald-50/60" : ""}`}>
              <td className="px-3 py-2">
                <b className="text-[#011D3F]">{m.algorithm_label}</b>
                <div className="font-mono text-[11px] text-[#8290A1]">{m.model_id}</div>
                {m.recommended && <span className="text-[11px] font-semibold text-emerald-700">★ {T(isID, "terbaik di validasi", "best on validation")}</span>}
              </td>
              <td className="px-3 py-2 font-semibold">{num(m.valid_auc, isID, 3)}</td>
              <td className="px-3 py-2">{num(m.test_auc, isID, 3)}</td>
              <td className="px-3 py-2 text-xs text-[#5A6B80]">{Object.entries(m.labels || {}).map(([k, v]) => `${k}=${v}`).join(", ")}</td>
              <td className="px-3 py-2"><span className="rounded bg-[#EEF2F7] px-2 py-0.5 text-xs font-semibold">{m.status}</span></td>
              <td className="px-3 py-2">
                {m.status !== "ACTIVE" && (
                  <Button variant="secondary" busy={busy === "activate"} onClick={() => onActivate(m.model_id)}>
                    {T(isID, "Aktifkan", "Activate")}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {info && !info.skipped && (
        <p className="mt-1 text-xs text-[#8290A1]">
          {T(isID, "Patokan tanpa ML", "Baseline without ML")} ({info.baseline_rule}): AUC {num(info.baseline_auc, isID, 3)}.
        </p>
      )}
    </div>
  );
}

// Label & urutan ringkasan (kode tetap dipakai di data; tampilan pakai bahasa biasa)
const SUMMARY_LABELS = {
  churn: {
    VERY_HIGH: ["Sangat tinggi", "Very high"], HIGH: ["Tinggi", "High"],
    MEDIUM: ["Sedang", "Medium"], LOW: ["Rendah", "Low"],
  },
  rfm: {
    Champions: ["Champions", "Champions"], Loyal: ["Loyal", "Loyal"], Potential: ["Potential", "Potential"],
    "Need Attention": ["Need Attention", "Need Attention"], "At Risk": ["At Risk", "At Risk"],
    Hibernating: ["Hibernating", "Hibernating"], "Not Scored": ["Belum dinilai", "Not scored"],
  },
  lifecycle: {
    NEW: ["Baru", "New"], ACTIVE: ["Aktif", "Active"], REACTIVATED: ["Kembali aktif", "Reactivated"],
    AT_RISK: ["Berisiko", "At risk"], LAPSED: ["Tidak aktif", "Lapsed"],
  },
  clv: {
    PLATINUM: ["Platinum", "Platinum"], GOLD: ["Gold", "Gold"], SILVER: ["Silver", "Silver"],
    BRONZE: ["Bronze", "Bronze"], INSUFFICIENT_HISTORY: ["Riwayat kurang (< 3 transaksi)", "Insufficient history"],
    NO_TRANSACTION: ["Belum bertransaksi", "No transaction"],
  },
  nba: {
    RETENTION_CALL_OFFER: ["Telepon retensi", "Retention call"],
    RETENTION_DISCOUNT_OFFER: ["Diskon retensi", "Retention discount"],
    REACTIVATION_OFFER: ["Tawaran reaktivasi", "Reactivation offer"],
    UPSELL_PREMIUM_OFFER: ["Tawaran upsell", "Upsell offer"],
    REPLENISH_REMINDER: ["Pengingat beli ulang", "Replenish reminder"],
    BRANCH_APPOINTMENT_SUGGESTION: ["Saran kunjungan cabang", "Branch visit suggestion"],
    COMPLAINT_RESOLUTION: ["Selesaikan keluhan", "Resolve complaint"],
    NO_ACTION: ["Tidak ada aksi", "No action"],
  },
};
SUMMARY_LABELS.purchase = { YA: ["Ya, belanja lagi", "Yes, buys again"], TIDAK: ["Tidak", "No"] };
SUMMARY_LABELS.upsell = { YA: ["Ya, belanja naik", "Yes, spends more"], TIDAK: ["Tidak", "No"] };
const label = (kind, code, isID) => {
  const m = SUMMARY_LABELS[kind]?.[code];
  return m ? m[isID ? 0 : 1] : code;
};
const BAR_COLOR = { VERY_HIGH: "bg-red-500", HIGH: "bg-orange-400", MEDIUM: "bg-yellow-400", LOW: "bg-emerald-500" };
const MUTED_KEYS = new Set(["Not Scored", "NO_TRANSACTION", "INSUFFICIENT_HISTORY", "NO_ACTION"]);

function Breakdown({ title, note, kind, data, isID }) {
  const labels = SUMMARY_LABELS[kind] || {};
  const entries = Object.entries(data || {});
  const order = Object.keys(labels);
  entries.sort((a, b) => {
    const ia = order.indexOf(a[0]); const ib = order.indexOf(b[0]);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || b[1] - a[1];
  });
  const total = entries.reduce((sum, [, v]) => sum + Number(v || 0), 0) || 1;
  return (
    <div className="rounded-md border border-[#E3E8EF] p-3">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <p className="text-sm font-semibold text-[#011D3F]">{title}</p>
        {note && <p className="text-[11px] text-[#8290A1]">{note}</p>}
      </div>
      <ul className="space-y-1.5">
        {entries.map(([k, v]) => {
          const share = Number(v || 0) / total;
          const label = labels[k] ? labels[k][isID ? 0 : 1] : k;
          const color = BAR_COLOR[k] || (MUTED_KEYS.has(k) ? "bg-[#C9D3DF]" : "bg-[#0868B2]");
          return (
            <li key={k} title={k} className="text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className={MUTED_KEYS.has(k) ? "text-[#8290A1]" : "text-[#172033]"}>{label}</span>
                <span className="shrink-0 tabular-nums text-[#5A6B80]">
                  <b className="text-[#172033]">{num(v, isID)}</b> · {sharePct(share, isID)}
                </span>
              </div>
              <div className="mt-0.5 h-1.5 rounded bg-[#EEF2F6]">
                <div className={`h-1.5 rounded ${color}`} style={{ width: `${Math.max(share * 100, 1)}%` }} />
              </div>
            </li>
          );
        })}
        {!entries.length && <li className="text-xs text-[#8290A1]">—</li>}
      </ul>
    </div>
  );
}

const sharePct = (v, isID) => (v != null && v > 0 && v < 0.005 ? "<1%" : pct(v, isID));
const fmtDate = (d, isID) => {
  if (!d) return "—";
  const t = new Date(`${String(d).slice(0, 10)}T00:00:00`);
  return Number.isNaN(t.getTime()) ? String(d)
    : t.toLocaleDateString(isID ? "id-ID" : "en-GB", { day: "numeric", month: "short", year: "numeric" });
};
const fmtWindow = (w, isID) => {
  const [a, b] = String(w || "").split(" s.d. ");
  return b ? `${fmtDate(a, isID)} – ${fmtDate(b, isID)}` : (w || "—");
};
const fmtStamp = (s, isID) => {
  const t = new Date(s);
  return Number.isNaN(t.getTime()) ? (s || "—")
    : t.toLocaleString(isID ? "id-ID" : "en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
};
const YES_TEXT = {
  purchase: ["diprediksi belanja lagi", "predicted to buy again"],
  upsell: ["diprediksi belanja naik", "predicted to spend more"],
};

function ModelCard({ t, m, isID }) {
  if (!m || m.skipped) {
    return <Stat label={t.id} value={T(isID, "Tidak dihitung", "Skipped")} sub={m?.reason} />;
  }
  return (
    <div className="rounded-md border border-[#E3E8EF] p-3">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-[#8290A1]">{t.id}</p>
      <p className="mt-1 text-sm font-semibold text-[#011D3F]">
        {m.algorithm || "—"}{" "}
        <span className="ml-1 rounded bg-[#EDF4FA] px-1.5 py-0.5 text-[10px] font-semibold text-[#1455A0]">
          {m.status === "BASELINE" ? T(isID, "model bawaan", "baseline") : T(isID, "hasil retrain", "retrained")}
        </span>
      </p>
      <p className="mt-1 text-xs text-[#5A6B80]">{T(isID, "Prediksi untuk", "Predicts")} {fmtWindow(m.window, isID)}</p>
      <dl className="mt-2 space-y-1 border-t border-[#EEF2F6] pt-2 text-xs text-[#5A6B80]">
        <div className="flex justify-between gap-2"><dt>{T(isID, "Diskor", "Scored")}</dt><dd className="font-semibold text-[#172033]">{num(m.scored, isID)} {T(isID, "pelanggan", "customers")}</dd></div>
        {m.yes !== undefined && YES_TEXT[t.key] && (
          <div className="flex justify-between gap-2"><dt className="first-letter:uppercase">{T(isID, ...YES_TEXT[t.key])}</dt><dd className="shrink-0 font-semibold text-[#172033]">{num(m.yes, isID)} ({sharePct(m.scored ? m.yes / m.scored : null, isID)})</dd></div>
        )}
      </dl>
    </div>
  );
}

function InferenceSummary({ inf, isID }) {
  const m = inf.models || {};
  return (
    <div className="space-y-3">
      {inf.stale && (
        <Notice tone="warn"><AlertTriangle size={14} className="mr-1 inline" />{T(isID, "Hasil ini sudah usang", "Results are stale")} ({inf.stale_reason}). {T(isID, "Jalankan inferensi lagi.", "Run inference again.")}</Notice>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-md border border-[#E3E8EF] p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-[#8290A1]">{T(isID, "Data sampai", "Data up to")}</p>
          <p className="mt-1 text-sm font-semibold text-[#011D3F]">{fmtDate(inf.cutoff, isID)}</p>
          <p className="mt-2 text-xs text-[#5A6B80]"><b className="text-[#172033]">{num(inf.customers, isID)}</b> {T(isID, "pelanggan", "customers")}</p>
        </div>
        {TARGETS.map((t) => <ModelCard key={t.key} t={t} m={m[t.key]} isID={isID} />)}
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        <Breakdown title={T(isID, "Risiko churn", "Churn risk")} note={T(isID, "pelanggan yang diskor", "scored customers")} kind="churn" data={m.churn?.bands} isID={isID} />
        <Breakdown title={T(isID, "Segmen RFM", "RFM segments")} kind="rfm" data={inf.rfm_segments} isID={isID} />
        <Breakdown title="Lifecycle" kind="lifecycle" data={inf.lifecycle} isID={isID} />
        <Breakdown title={T(isID, "Tier CLV", "CLV tiers")} kind="clv" data={inf.clv_tiers} isID={isID} />
        <div className="md:col-span-2 xl:col-span-2">
          <Breakdown title={T(isID, "Aksi NBA (Next Best Action)", "NBA (Next Best Action)")} kind="nba" data={inf.nba_actions} isID={isID} />
        </div>
      </div>
      <p className="text-xs text-[#8290A1]">
        {T(isID, "Aturan versi", "Rules version")} v{inf.rules_version} · {T(isID, "dijalankan", "run at")} {fmtStamp(inf.at, isID)} · {T(isID, "lama proses", "took")} {num(inf.seconds, isID)} {T(isID, "detik", "s")}
      </p>
    </div>
  );
}

// ------------------------------------------------------------------ pengaturan aturan

function NumberField({ label, value, onChange, step = 1, hint, locked }) {
  return (
    <label className="block text-sm">
      <span className="text-xs font-semibold text-[#5A6B80]">{label} {locked && <Lock size={11} className="inline" />}</span>
      <input type="number" step={step} value={value ?? ""} disabled={locked}
        onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
        className="mt-1 w-full rounded-md border border-[#DCE3EC] px-3 py-1.5 text-sm disabled:bg-[#F7F8FC]" />
      {hint && <span className="mt-0.5 block text-[11px] text-[#8290A1]">{hint}</span>}
    </label>
  );
}

function leafPaths(cond, path = []) {
  if (!cond || cond.always) return [];
  if (cond.all) return cond.all.flatMap((c, i) => leafPaths(c, [...path, "all", i]));
  if (cond.any) return cond.any.flatMap((c, i) => leafPaths(c, [...path, "any", i]));
  return [{ path, cond }];
}
function setIn(obj, path, value) {
  if (!path.length) return value;
  const [k, ...rest] = path;
  const copy = Array.isArray(obj) ? [...obj] : { ...obj };
  copy[k] = setIn(obj[k], rest, value);
  return copy;
}

function RulesSection({ isID, companyId, busy, run, refresh }) {
  const [data, setData] = useState(null);
  const [v, setV] = useState(null);
  const [note, setNote] = useState("");
  const load = useCallback(async () => {
    const res = await getApiResponse(`/api/admin/companies/${companyId}/rules`);
    setData(res.data);
    setV(res.data.values);
  }, [companyId]);
  useEffect(() => {
    load();
  }, [load]);
  if (!v) return <p className="text-sm text-[#8290A1]"><Loader2 size={14} className="inline animate-spin" /> …</p>;
  const set = (path, value) => setV((cur) => setIn(cur, path, value));
  const changedLabels = data && Object.keys(v.labels).filter((k) => v.labels[k] !== data.values.labels[k]);

  const save = () =>
    run(
      "save",
      async () => {
        await postApi(`/api/admin/companies/${companyId}/rules`, { values: v, note });
        setNote("");
        await load();
        await refresh();
      },
      changedLabels?.length
        ? T(isID, "Tersimpan. Definisi label berubah: latih ulang target terkait di menu Data & Model (Admin).", "Saved. Retrain required.")
        : T(isID, "Tersimpan. Jalankan inferensi lagi supaya hasil memakai aturan baru.", "Saved. Run inference again."),
    );
  const reset = () =>
    run(
      "reset",
      async () => {
        await postApi(`/api/admin/companies/${companyId}/rules/reset`);
        await load();
        await refresh();
      },
      T(isID, "Kembali ke nilai bawaan (aturan lama).", "Reset to defaults."),
    );

  return (
    <>
      <Notice>
        {T(isID, "Versi aturan", "Rules version")}: <b>v{data.meta.version}</b> · {data.meta.updated_by} {data.meta.updated_at ? `· ${data.meta.updated_at}` : ""}
      </Notice>

      <Card title={T(isID, "1. Definisi label (mengubah ini = wajib latih ulang)", "1. Label definitions (retrain required)")}>
        <div className="grid gap-3 md:grid-cols-5">
          <NumberField label={T(isID, "Churn: tidak belanja dalam … hari", "Churn days")} value={v.labels.churn_days} onChange={(x) => set(["labels", "churn_days"], x)} hint={T(isID, "bawaan 90", "default 90")} />
          <NumberField label={T(isID, "Aktif: belanja dalam … hari terakhir", "Active days")} value={v.labels.active_days} onChange={(x) => set(["labels", "active_days"], x)} hint={T(isID, "bawaan 180 (populasi yang diskor)", "default 180")} />
          <NumberField label={T(isID, "Purchase: belanja dalam … hari", "Purchase days")} value={v.labels.purchase_days} onChange={(x) => set(["labels", "purchase_days"], x)} hint={T(isID, "bawaan 30", "default 30")} />
          <NumberField label={T(isID, "Upsell: dihitung dalam … hari", "Upsell days")} value={v.labels.upsell_days} onChange={(x) => set(["labels", "upsell_days"], x)} hint={T(isID, "bawaan 90", "default 90")} />
          <NumberField label={T(isID, "Upsell: belanja naik minimal …%", "Upsell %")} value={v.labels.upsell_pct} onChange={(x) => set(["labels", "upsell_pct"], x)} hint={T(isID, "bawaan 20%", "default 20%")} />
        </div>
        {changedLabels?.length > 0 && (
          <div className="mt-3"><Notice tone="warn"><AlertTriangle size={14} className="mr-1 inline" />{T(isID, "Definisi label diubah", "Labels changed")}: {changedLabels.join(", ")}. {T(isID, "Setelah disimpan, model target terkait wajib dilatih ulang sebelum inferensi.", "Retrain after saving.")}</Notice></div>
        )}
      </Card>

      <Card title={T(isID, "2. Band skor", "2. Score bands")}>
        <div className="grid gap-3 md:grid-cols-4">
          {["LOW → MEDIUM", "MEDIUM → HIGH", "HIGH → VERY_HIGH"].map((lbl, i) => (
            <NumberField key={lbl} label={`${T(isID, "Batas", "Cut")} ${lbl}`} step={0.05} value={v.bands.cuts[i]}
              onChange={(x) => set(["bands", "cuts", i], x)} hint={T(isID, "bawaan", "default") + ` ${[0.3, 0.5, 0.7][i]}`} />
          ))}
          <NumberField label={T(isID, "Batas YA (purchase & upsell)", "YES threshold")} step={0.05} value={v.bands.yes_threshold}
            onChange={(x) => set(["bands", "yes_threshold"], x)} hint={T(isID, "bawaan 0,5", "default 0.5")} />
        </div>
      </Card>

      <Card title={T(isID, "3. RFM dan segmen", "3. RFM & segments")}
        subtitle={T(isID, "Skor R, F, M tetap kuintil 1–5 dari data perusahaan (dikunci). Yang bisa diatur: periode, batas pelanggan baru, dan aturan tiap segmen (dicek berurutan dari atas).", "Quintile scoring is fixed; segments are editable.")}>
        <div className="mb-3 grid gap-3 md:grid-cols-3">
          <NumberField label={T(isID, "Periode R/F/M (hari)", "Window days")} value={v.rfm.window_days} onChange={(x) => set(["rfm", "window_days"], x)} hint={T(isID, "bawaan 365", "default 365")} />
          <NumberField label={T(isID, "Belum dinilai bila transaksi pertama < … hari", "New days")} value={v.rfm.new_days} onChange={(x) => set(["rfm", "new_days"], x)} hint={T(isID, "bawaan 60", "default 60")} />
          <NumberField label={T(isID, "Cara skor", "Scoring")} value={undefined} onChange={() => {}} locked hint={v.rfm.method} />
        </div>
        <table className="w-full text-left text-sm">
          <thead className="bg-[#F7F8FC] text-xs text-[#5A6B80]">
            <tr><th className="px-3 py-2">{T(isID, "Segmen", "Segment")}</th><th className="px-3 py-2">{T(isID, "Syarat", "Conditions")}</th></tr>
          </thead>
          <tbody>
            {v.rfm.segments.map((s, i) => (
              <tr key={i} className="border-t border-[#F0F3F7] align-top">
                <td className="px-3 py-2">
                  <input value={s.segment} onChange={(e) => set(["rfm", "segments", i, "segment"], e.target.value)}
                    className="w-40 rounded-md border border-[#DCE3EC] px-2 py-1 text-sm" />
                </td>
                <td className="px-3 py-2">
                  {s.when.always ? <span className="text-xs text-[#5A6B80]">{T(isID, "sisanya (selalu cocok)", "everything else")}</span> : (
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      {s.when.any && <span className="text-[#8290A1]">{T(isID, "salah satu:", "any of:")}</span>}
                      {leafPaths(s.when).map(({ path, cond }) => (
                        <span key={path.join(".")} className="inline-flex items-center gap-1 rounded bg-[#F7F8FC] px-2 py-1">
                          {path.includes("any") && !s.when.any ? (
                            <span className="text-[#8290A1]">
                              {path[path.length - 1] === 0 ? T(isID, "dan salah satu:", "and any of:") : T(isID, "atau", "or")}
                            </span>
                          ) : null}
                          <b>{cond.field}</b>
                          <select value={cond.op} onChange={(e) => set(["rfm", "segments", i, "when", ...path, "op"], e.target.value)}
                            className="rounded border border-[#DCE3EC] px-1 py-0.5">
                            {[">=", "<=", "==", ">", "<"].map((o) => <option key={o}>{o}</option>)}
                          </select>
                          <input type="number" min={1} max={5} value={cond.value}
                            onChange={(e) => set(["rfm", "segments", i, "when", ...path, "value"], Number(e.target.value))}
                            className="w-12 rounded border border-[#DCE3EC] px-1 py-0.5" />
                        </span>
                      ))}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card title={T(isID, "4. Lifecycle", "4. Lifecycle")}>
        <div className="grid gap-3 md:grid-cols-3">
          <NumberField label={T(isID, "NEW: transaksi pertama < … hari", "New days")} value={v.lifecycle.new_days} onChange={(x) => set(["lifecycle", "new_days"], x)} hint={T(isID, "bawaan 60", "default 60")} />
          <NumberField label={T(isID, "ACTIVE: belanja terakhir ≤ … hari", "Active days")} value={v.lifecycle.active_days} onChange={(x) => set(["lifecycle", "active_days"], x)} hint={T(isID, "bawaan 90", "default 90")} />
          <NumberField label={T(isID, "AT_RISK sampai … hari (lebih = LAPSED)", "Lapsed days")} value={v.lifecycle.lapsed_days} onChange={(x) => set(["lifecycle", "lapsed_days"], x)} hint={T(isID, "bawaan 180", "default 180")} />
        </div>
      </Card>

      <Card title="5. CLV" subtitle={T(isID, "Rumus (dikunci, sesuai FRD): nilai historis + laju belanja/bulan × 12 × rata-rata nilai × (1 − skor churn)^4. Tier: BRONZE bila proyeksi < 1 transaksi; sisanya tersil SILVER / GOLD / PLATINUM.", "Formula fixed per FRD.")}>
        <div className="grid gap-3 md:grid-cols-4">
          <NumberField label={T(isID, "Horizon (bulan)", "Horizon (months)")} value={v.clv.horizon_months} onChange={() => {}} locked hint={T(isID, "dikunci 12 bulan (FRD 9.3)", "fixed 12")} />
          <NumberField label={T(isID, "Minimal transaksi untuk dapat tier", "Min transactions")} value={v.clv.min_transactions} onChange={(x) => set(["clv", "min_transactions"], x)} hint={T(isID, "bawaan 3", "default 3")} />
          <NumberField label={T(isID, "Minimal bulan aktif", "Min active months")} value={v.clv.min_active_months} onChange={(x) => set(["clv", "min_active_months"], x)} hint={T(isID, "bawaan 3", "default 3")} />
          <NumberField label={T(isID, "Batas atas proyeksi (persentil)", "Cap percentile")} value={v.clv.cap_percentile} onChange={(x) => set(["clv", "cap_percentile"], x)} hint={T(isID, "bawaan 99", "default 99")} />
        </div>
      </Card>

      <Card title="6. NBA" subtitle={T(isID, "Aturan lama nba_rules_v1: EV = peluang × kontribusi pendapatan × bobot − biaya insentif. EV tertinggi dipilih; di bawah ambang → NO_ACTION.", "Previous rules nba_rules_v1.")}>
        <div className="mb-3 grid gap-3 md:grid-cols-5">
          <NumberField label={T(isID, "Ambang EV minimum (Rp)", "Min EV")} step={1000} value={v.nba.min_ev_threshold} onChange={(x) => set(["nba", "min_ev_threshold"], x)} hint={T(isID, "bawaan 10.000", "default 10,000")} />
          <NumberField label={T(isID, "Bernilai tinggi = belanja 12 bln ≥ persentil", "High-value percentile")} value={v.nba.high_value_percentile} onChange={(x) => set(["nba", "high_value_percentile"], x)} hint={T(isID, "bawaan 75", "default 75")} />
          <NumberField label={T(isID, "Insentif RENDAH (Rp)", "LOW incentive")} step={5000} value={v.nba.incentive_bands.RENDAH} onChange={(x) => set(["nba", "incentive_bands", "RENDAH"], x)} hint={T(isID, "bawaan 25.000", "default 25,000")} />
          <NumberField label={T(isID, "Insentif SEDANG (Rp)", "MEDIUM incentive")} step={5000} value={v.nba.incentive_bands.SEDANG} onChange={(x) => set(["nba", "incentive_bands", "SEDANG"], x)} hint={T(isID, "bawaan 75.000", "default 75,000")} />
          <NumberField label={T(isID, "Batas insentif global (Rp)", "Global max")} step={5000} value={v.nba.global_max_incentive} onChange={(x) => set(["nba", "global_max_incentive"], x)} hint={T(isID, "bawaan 100.000", "default 100,000")} />
        </div>
        <table className="w-full text-left text-sm">
          <thead className="bg-[#F7F8FC] text-xs text-[#5A6B80]">
            <tr>
              <th className="px-3 py-2">{T(isID, "Aktif", "On")}</th>
              <th className="px-3 py-2">{T(isID, "Aksi", "Action")}</th>
              <th className="px-3 py-2">{T(isID, "Skor peluang", "Propensity")}</th>
              <th className="px-3 py-2">{T(isID, "Bobot", "Weight")}</th>
              <th className="px-3 py-2">{T(isID, "Band insentif", "Incentive band")}</th>
              <th className="px-3 py-2">{T(isID, "Kanal", "Channels")}</th>
            </tr>
          </thead>
          <tbody>
            {v.nba.catalog.map((a, i) => (
              <tr key={a.action_id} className="border-t border-[#F0F3F7]">
                <td className="px-3 py-2"><input type="checkbox" checked={a.active !== false} onChange={(e) => set(["nba", "catalog", i, "active"], e.target.checked)} /></td>
                <td className="px-3 py-2">
                  <b className="text-[#011D3F]">{a.action_id}</b>
                  <div className="text-xs text-[#5A6B80]">{a.description}{a.note ? ` · ${a.note}` : ""}</div>
                </td>
                <td className="px-3 py-2 text-xs">{a.propensity}</td>
                <td className="px-3 py-2">
                  <input type="number" step={0.05} value={a.action_weight} onChange={(e) => set(["nba", "catalog", i, "action_weight"], Number(e.target.value))}
                    className="w-20 rounded border border-[#DCE3EC] px-1 py-0.5 text-sm" />
                </td>
                <td className="px-3 py-2">
                  <select value={a.incentive_band} onChange={(e) => set(["nba", "catalog", i, "incentive_band"], e.target.value)}
                    className="rounded border border-[#DCE3EC] px-1 py-0.5 text-sm">
                    {Object.keys(v.nba.incentive_bands).map((b) => <option key={b}>{b}</option>)}
                  </select>
                </td>
                <td className="px-3 py-2 text-xs">{a.allowed_channels.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-3 rounded-md border border-[#E3E8EF] bg-[#F7F8FC] p-3 text-xs text-[#5A6B80]">
          <Lock size={12} className="mr-1 inline" />
          {T(isID, "Dikunci (prinsip FRD, tidak bisa diubah): tanpa consent marketing → NO_ACTION; keluhan prioritas tinggi yang belum selesai → COMPLAINT_RESOLUTION, bukan aksi komersial.", "Locked: no consent → NO_ACTION; open severe complaint → COMPLAINT_RESOLUTION.")}
        </div>
      </Card>

      <div className="sticky bottom-0 flex flex-wrap items-center gap-2 rounded-lg border border-[#E3E8EF] bg-white p-3 shadow-sm">
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder={T(isID, "Catatan perubahan (opsional)", "Change note")}
          className="w-80 max-w-full rounded-md border border-[#DCE3EC] px-3 py-2 text-sm" />
        <Button onClick={save} busy={busy === "save"}><Save size={15} /> {T(isID, "Simpan aturan", "Save rules")}</Button>
        <Button variant="secondary" onClick={() => setV(data.values)}>{T(isID, "Batalkan perubahan", "Discard")}</Button>
        <Button variant="secondary" onClick={reset} busy={busy === "reset"}><RotateCcw size={15} /> {T(isID, "Kembalikan ke nilai bawaan", "Reset to defaults")}</Button>
      </div>

      <Card title={T(isID, "Riwayat perubahan aturan", "Rule history")}>
        {data.history.length === 0 ? <p className="text-sm text-[#8290A1]">{T(isID, "Belum ada perubahan, masih nilai bawaan.", "No changes yet.")}</p> : (
          <ul className="space-y-2 text-sm">
            {data.history.map((h) => (
              <li key={h.version} className="border-b border-[#F0F3F7] pb-2">
                <b>v{h.version}</b> · {h.updated_at} · {h.updated_by} {h.note ? `· ${h.note}` : ""}
                <div className="text-xs text-[#5A6B80]">{(h.changes || []).slice(0, 8).map((c) => `${c.field}: ${JSON.stringify(c.from)} → ${JSON.stringify(c.to)}`).join(" · ")}</div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

// ------------------------------------------------------------------ hasil per pelanggan

const FACETS = [
  ["churn_band", "churn", ["Risiko churn", "Churn risk"]],
  ["purchase_flag", "purchase", ["Purchase 30 hari", "Purchase"]],
  ["upsell_flag", "upsell", ["Upsell", "Upsell"]],
  ["rfm_segment", "rfm", ["Segmen RFM", "RFM segment"]],
  ["lifecycle", "lifecycle", ["Lifecycle", "Lifecycle"]],
  ["clv_tier", "clv", ["Tier CLV", "CLV tier"]],
  ["nba_action", "nba", ["Aksi NBA", "NBA action"]],
];
const EMPTY = { q: "", churn_band: "", purchase_flag: "", upsell_flag: "", rfm_segment: "", lifecycle: "", clv_tier: "", nba_action: "", sort: "churn" };
const PAGE = 25;

function ResultsSection({ isID, companyId, onNavigate }) {
  const [filters, setFilters] = useState(EMPTY);
  const [offset, setOffset] = useState(0);
  const [res, setRes] = useState(null);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const r = await getApiResponse(`/api/admin/companies/${companyId}/results`, { ...filters, limit: PAGE, offset });
      setRes(r.data);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, [companyId, filters, offset]);
  useEffect(() => {
    const id = setTimeout(load, 200);
    return () => clearTimeout(id);
  }, [load]);
  const setF = (patch) => {
    setOffset(0);
    setFilters((f) => ({ ...f, ...patch }));
  };
  const toggle = (k, val) => {
    const cur = filters[k] ? filters[k].split(",") : [];
    setF({ [k]: (cur.includes(val) ? cur.filter((x) => x !== val) : [...cur, val]).join(",") });
  };
  const inf = res?.inference;

  if (res && !inf) {
    return (
      <Notice>
        {T(isID, "Belum ada hasil inferensi untuk perusahaan ini.", "No inference results yet.")}{" "}
        <button type="button" className="font-semibold underline" onClick={() => onNavigate?.("Data & Model (Admin)")}>{T(isID, "Buka Data & Model (Admin)", "Open Data & Model")}</button>
      </Notice>
    );
  }

  return (
    <>
      {inf && (
        <Card title={T(isID, "Ringkasan", "Summary")}>
          <InferenceSummary inf={inf} isID={isID} />
        </Card>
      )}
      <Card title={T(isID, "Hasil per pelanggan", "Per-customer results")}>
        <div className="mb-3 flex flex-wrap gap-2">
          <div className="relative">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#8290A1]" />
            <input value={filters.q} onChange={(e) => setF({ q: e.target.value })} placeholder={T(isID, "Cari nama / ID", "Search")}
              className="w-64 rounded-md border border-[#DCE3EC] py-2 pl-9 pr-3 text-sm" />
          </div>
          <select value={filters.sort} onChange={(e) => setF({ sort: e.target.value })} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm">
            <option value="churn">{T(isID, "Urut: peluang churn", "Sort: churn")}</option>
            <option value="purchase">{T(isID, "Urut: peluang purchase", "Sort: purchase")}</option>
            <option value="upsell">{T(isID, "Urut: peluang upsell", "Sort: upsell")}</option>
            <option value="clv">{T(isID, "Urut: CLV terbesar", "Sort: CLV")}</option>
            <option value="ev">{T(isID, "Urut: EV NBA terbesar", "Sort: NBA EV")}</option>
            <option value="recency">{T(isID, "Urut: paling baru belanja", "Sort: recency")}</option>
            <option value="name">{T(isID, "Urut: nama", "Sort: name")}</option>
          </select>
          <Button variant="secondary" onClick={() => setF(EMPTY)}>{T(isID, "Reset filter", "Reset")}</Button>
        </div>
        <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
          {FACETS.map(([k, kind, title]) => {
            const order = Object.keys(SUMMARY_LABELS[kind] || {});
            const items = Object.entries(res?.facets?.[k] || {}).sort((a, b) => {
              const ia = order.indexOf(a[0]); const ib = order.indexOf(b[0]);
              return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || b[1] - a[1];
            });
            const active = (filters[k] || "").split(",").filter(Boolean).length;
            return (
              <div key={k} className={`rounded-md border p-2.5 ${kind === "nba" ? "md:col-span-2 xl:col-span-3" : ""} ${active ? "border-[#0868B2]/40 bg-[#F4F9FD]" : "border-[#E3E8EF]"}`}>
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="text-xs font-semibold text-[#5A6B80]">{title[isID ? 0 : 1]}</span>
                  {active > 0 && (
                    <button type="button" onClick={() => setF({ [k]: "" })} className="text-[11px] font-semibold text-[#0868B2]">
                      {T(isID, "hapus", "clear")} ({active})
                    </button>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {items.map(([val, n]) => {
                    const on = (filters[k] || "").split(",").includes(val);
                    const muted = MUTED_KEYS.has(val) || val === "TIDAK";
                    return (
                      <button key={val} type="button" title={val} onClick={() => toggle(k, val)}
                        className={`rounded-full border px-2.5 py-1 text-xs ${on ? "border-[#0868B2] bg-[#0868B2] font-semibold text-white" : `border-[#DCE3EC] bg-white ${muted ? "text-[#8290A1]" : "text-[#011D3F]"} hover:border-[#0868B2]`}`}>
                        {label(kind, val, isID)} <span className={on ? "opacity-80" : "text-[#8290A1]"}>{num(n, isID)}</span>
                      </button>
                    );
                  })}
                  {!items.length && <span className="text-xs text-[#8290A1]">—</span>}
                </div>
              </div>
            );
          })}
        </div>
        {error && <div className="mt-3"><Notice tone="error">{error}</Notice></div>}
        <p className="mt-3 text-sm text-[#5A6B80]">
          {loading && <Loader2 size={14} className="mr-1 inline animate-spin" />}
          <b className="text-[#011D3F]">{num(res?.total, isID)}</b> {T(isID, "pelanggan sesuai filter", "customers match")}
        </p>
        <div className="mt-2 overflow-x-auto rounded-md border border-[#E3E8EF]">
          <table className="w-full min-w-[1050px] text-left text-sm">
            <thead className="bg-[#F7F8FC] text-xs text-[#5A6B80]">
              <tr>
                <th className="w-6 px-2 py-2"></th>
                <th className="px-3 py-2">{T(isID, "Pelanggan", "Customer")}</th>
                <th className="px-3 py-2">Lifecycle</th>
                <th className="px-3 py-2">Churn</th>
                <th className="px-3 py-2">Purchase</th>
                <th className="px-3 py-2">Upsell</th>
                <th className="px-3 py-2">RFM</th>
                <th className="px-3 py-2">CLV</th>
                <th className="px-3 py-2">NBA</th>
              </tr>
            </thead>
            <tbody>
              {(res?.rows || []).map((r) => (
                <ResultRow key={r.customer_id} r={r} isID={isID} open={open === r.customer_id} onToggle={() => setOpen(open === r.customer_id ? null : r.customer_id)} />
              ))}
              {res && res.rows.length === 0 && (
                <tr><td colSpan={9} className="px-4 py-6 text-center text-[#8290A1]">{T(isID, "Tidak ada pelanggan yang cocok.", "No matches.")}</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {res?.total > PAGE && (
          <div className="mt-2 flex items-center justify-between text-sm">
            <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="font-semibold text-[#0868B2] disabled:text-[#C0C8D4]">← {T(isID, "Sebelumnya", "Previous")}</button>
            <span className="text-[#5A6B80]">{offset + 1}–{Math.min(offset + PAGE, res.total)} / {num(res.total, isID)}</span>
            <button type="button" disabled={offset + PAGE >= res.total} onClick={() => setOffset(offset + PAGE)} className="font-semibold text-[#0868B2] disabled:text-[#C0C8D4]">{T(isID, "Berikutnya", "Next")} →</button>
          </div>
        )}
      </Card>
    </>
  );
}

function Prob({ p, label: code, text, isID }) {
  if (p === null || p === undefined) return <span className="text-xs text-[#8290A1]">—</span>;
  const cls = BAND_STYLE[code] || (code === "YA" ? "bg-emerald-100 text-emerald-700" : "bg-[#EEF2F7] text-[#5A6B80]");
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <b>{pct(p, isID)}</b>
      <span className={`whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-semibold ${cls}`}>{text || code}</span>
    </span>
  );
}

function ResultRow({ r, isID, open, onToggle }) {
  return (
    <>
      <tr className="cursor-pointer border-t border-[#F0F3F7] hover:bg-[#FAFBFD]" onClick={onToggle}>
        <td className="px-2 py-2 text-[#8290A1]">{open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</td>
        <td className="px-3 py-2">
          <div className="font-semibold text-[#011D3F]">{r.full_name}</div>
          <div className="font-mono text-[11px] text-[#8290A1]">{r.customer_id} · {r.city || "—"}</div>
        </td>
        <td className="px-3 py-2 text-xs font-semibold" title={r.lifecycle}>{label("lifecycle", r.lifecycle, isID)}</td>
        <td className="px-3 py-2">
          {r.churn_probability === null
            ? <span className="text-xs text-[#8290A1]">{r.churn_status === "NOT_SCORED_NO_PURCHASE" ? T(isID, "belum belanja", "no purchase") : T(isID, "tidak aktif", "inactive")}</span>
            : <Prob p={r.churn_probability} label={r.churn_band} text={label("churn", r.churn_band, isID)} isID={isID} />}
        </td>
        <td className="px-3 py-2"><Prob p={r.purchase_probability} label={r.purchase_flag} text={r.purchase_flag === "YA" ? T(isID, "Ya", "Yes") : r.purchase_flag === "TIDAK" ? T(isID, "Tidak", "No") : r.purchase_flag} isID={isID} /></td>
        <td className="px-3 py-2"><Prob p={r.upsell_probability} label={r.upsell_flag} text={r.upsell_flag === "YA" ? T(isID, "Ya", "Yes") : r.upsell_flag === "TIDAK" ? T(isID, "Tidak", "No") : r.upsell_flag} isID={isID} /></td>
        <td className="px-3 py-2">
          {r.rfm_code ? <><b className="whitespace-nowrap font-mono">{r.rfm_code}</b> <span className="text-xs text-[#5A6B80]">· {r.rfm_segment}</span></> : <span className="text-xs text-[#8290A1]">{label("rfm", r.rfm_segment, isID)}</span>}
        </td>
        <td className="px-3 py-2"><span className="whitespace-nowrap">{rp(r.clv_total, isID)}</span> <div className="text-[11px] text-[#5A6B80]" title={r.clv_tier}>{label("clv", r.clv_tier, isID)}</div></td>
        <td className="px-3 py-2 text-xs" title={r.nba_action}><b>{label("nba", r.nba_action, isID)}</b><div className="text-[#5A6B80]">{r.nba_channel || ""}</div></td>
      </tr>
      {open && (
        <tr className="bg-[#FAFBFD]">
          <td></td>
          <td colSpan={8} className="px-3 pb-3 pt-1 text-sm">
            <div className="grid gap-4 md:grid-cols-4">
              <div>
                <p className="text-xs font-semibold text-[#5A6B80]">{T(isID, "3 alasan churn", "Churn reasons")}</p>
                {r.churn_reason_1 ? (
                  <ol className="ml-4 list-decimal">{[r.churn_reason_1, r.churn_reason_2, r.churn_reason_3].filter(Boolean).map((x) => <li key={x}>{x}</li>)}</ol>
                ) : <p className="text-[#8290A1]">—</p>}
              </div>
              <div>
                <p className="text-xs font-semibold text-[#5A6B80]">Purchase & Upsell</p>
                <p><b>Purchase:</b> {r.purchase_reason || "—"}</p>
                <p className="mt-1"><b>Upsell:</b> {r.upsell_reason || T(isID, "tidak diskor (tidak ada belanja 90 hari terakhir)", "not scored")}</p>
              </div>
              <div>
                <p className="text-xs font-semibold text-[#5A6B80]">RFM & CLV</p>
                <p>{r.rfm_code ? `R ${r.R} · F ${r.F} · M ${r.M}` : r.rfm_status}</p>
                <p className="mt-1">{T(isID, "Historis", "Historical")} {rp(r.clv_historical, isID)} + {T(isID, "proyeksi 12 bln", "12-month forward")} {rp(r.clv_forward, isID)}</p>
                <p className="text-xs text-[#5A6B80]">{num(r.n_transactions, isID)} {T(isID, "transaksi", "transactions")} · {T(isID, "belanja terakhir", "last purchase")} {r.recency === null ? "—" : `${num(r.recency, isID)} ${T(isID, "hari lalu", "days ago")}`}</p>
              </div>
              <div>
                <p className="text-xs font-semibold text-[#5A6B80]">NBA</p>
                <p><b>{label("nba", r.nba_action, isID)}</b> {r.nba_channel ? `· ${r.nba_channel}` : ""}</p>
                <p className="text-xs text-[#5A6B80]">{r.nba_reason}</p>
                {r.nba_second_action && <p className="text-xs text-[#8290A1]">{T(isID, "Alternatif", "Runner-up")}: {label("nba", r.nba_second_action, isID)}</p>}
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
