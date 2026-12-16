import { useState } from "react";
import { ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import { MetricCard, Notice, StatusBadge } from "../components/WorkflowUi";
import { newRequestId } from "../data/workflowOptions";
import useApi from "../hooks/useApi";
import { postApi } from "../services/api";
import { formatCount, formatCurrency, formatPercent } from "../utils/format";

const T = (isID, id, en) => (isID ? id : en);
const TABS = [
  { key: "models", id: "Model & Explainability", en: "Models & Explainability" },
  { key: "drift", id: "Drift", en: "Drift" },
  { key: "features", id: "Feature", en: "Features" },
  { key: "quality", id: "Kualitas Data", en: "Data Quality" },
  { key: "privacy", id: "Privasi & Aturan", en: "Privacy & Rules" },
  { key: "identity", id: "Merge Identitas", en: "Identity Merge" },
  { key: "revenue", id: "Refund", en: "Refunds" },
];

function Card({ title, children, note }) {
  return (
    <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      {title && <h2 className="font-semibold text-[#102A43]">{title}</h2>}
      {note && <p className="mt-1 text-sm text-[#52677F]">{note}</p>}
      <div className={title ? "mt-3" : ""}>{children}</div>
    </section>
  );
}

function Table({ columns, rows: data, empty }) {
  if (!data?.length) return <p className="text-sm text-[#718198]">{empty || "—"}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
          <tr>{columns.map((c) => <th key={c.key} className="px-3 py-2">{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {data.map((r, i) => (
            <tr key={r.id || r.model_id || r.metric || i} className="border-t border-[#E3E8EF] align-top">
              {columns.map((c) => <td key={c.key} className="px-3 py-2">{c.render ? c.render(r) : String(r[c.key] ?? "—")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Input({ label, value, onChange, ...rest }) {
  return (
    <label className="grid gap-1 text-xs font-semibold text-[#52677F]">
      {label}
      <input value={value} onChange={(e) => onChange(e.target.value)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal text-[#172033]" {...rest} />
    </label>
  );
}

function Btn({ children, onClick, disabled, tone = "primary" }) {
  const colors = { primary: "bg-[#1455A0] text-white", green: "bg-[#16805D] text-white", red: "bg-[#B42318] text-white", ghost: "border border-[#DCE3EC] text-[#1455A0]" };
  return <button type="button" disabled={disabled} onClick={onClick} className={`rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-40 ${colors[tone]}`}>{children}</button>;
}

function useAction() {
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);
  async function run(path, body, after) {
    setBusy(true);
    setNotice(null);
    try {
      const result = await postApi(path, body);
      setNotice({ tone: "success", text: result.message });
      after?.(result);
      return result;
    } catch (error) {
      setNotice({ tone: "error", text: error.message });
      return null;
    } finally {
      setBusy(false);
    }
  }
  return { notice, busy, run };
}

const statusTone = (s) => ({ ACTIVE: "APPROVED", RETIRED: "COMPLETED", SUSPENDED: "BLOCKED", REJECTED: "REJECTED", PENDING_VALIDATION: "SUBMITTED", STABLE: "ALLOWED", WARNING: "SUBMITTED", ALERT: "BLOCKED", PASS: "ALLOWED", QUALITY_WARNING: "BLOCKED", DRAFT: "DRAFT", DEPRECATED: "COMPLETED", MERGED: "APPROVED", UNMERGED: "COMPLETED" }[s] || s);

/* ------------------------------------------------------------------ Models */

function ModelsTab({ isID }) {
  const models = useApi("/api/governance/models");
  const explain = useApi("/api/governance/explainability");
  const { notice, busy, run } = useAction();
  const [reason, setReason] = useState("");
  const act = (id, action) => run(`/api/governance/models/${id}/${action}`, { reason: reason || action }, () => models.retry());
  const register = () => run("/api/governance/models", {
    model_type: "CHURN", version: `retrain-${Date.now().toString(36)}`, algorithm: "Logistic Regression (latih ulang, fitur cutoff)",
    outcome_window_days: 90, copy_evidence_from: "churn-lr-cutoff-2026-06-29",
  }, () => models.retry());
  const e = explain.data;
  return (
    <div className="space-y-4">
      <Card title={T(isID, "Registri model", "Model registry")} note={models.data?.rule}>
        <ApiState loading={models.loading} error={models.error} retry={models.retry} />
        <div className="mb-3 flex flex-wrap items-end gap-2">
          <Input label={T(isID, "Alasan / catatan validator", "Validator reason")} value={reason} onChange={setReason} placeholder={T(isID, "mis. evaluasi lengkap", "e.g. evidence complete")} />
          <Btn tone="ghost" onClick={register} disabled={busy}>{T(isID, "Daftarkan kandidat churn (peran ini = pembuat)", "Register churn candidate (this role = author)")}</Btn>
        </div>
        <Table rows={models.data?.items} columns={[
          { key: "model_id", label: "Model", render: (r) => <><p className="font-medium">{r.model_id}</p><p className="text-xs text-[#718198]">{r.algorithm}</p></> },
          { key: "model_type", label: T(isID, "Jenis", "Type") },
          { key: "status", label: "Status", render: (r) => <><StatusBadge value={statusTone(r.status)} label={r.status} /><p className="mt-1 text-xs text-[#718198]">{r.status_reason}</p></> },
          { key: "author_role", label: T(isID, "Pembuat / validator", "Author / validator"), render: (r) => `${r.author_role} / ${r.validated_role || "—"}` },
          { key: "missing_evidence", label: T(isID, "Bukti kurang", "Missing evidence"), render: (r) => r.missing_evidence?.join(", ") || "—" },
          { key: "actions", label: "", render: (r) => (
            <div className="flex flex-wrap gap-1">
              {["TRAINED", "EVALUATED"].includes(r.status) && <Btn tone="ghost" disabled={busy} onClick={() => act(r.model_id, "submit")}>{T(isID, "Ajukan validasi", "Submit")}</Btn>}
              {["PENDING_VALIDATION", "SUSPENDED"].includes(r.status) && <Btn tone="green" disabled={busy} onClick={() => act(r.model_id, "promote")}>{T(isID, "Aktifkan", "Promote")}</Btn>}
              {r.status === "ACTIVE" && r.model_type !== "CLV" && <Btn tone="red" disabled={busy} onClick={() => act(r.model_id, "suspend")}>{T(isID, "Tangguhkan", "Suspend")}</Btn>}
            </div>
          ) },
        ]} />
        {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
        <p className="mt-2 text-xs text-[#718198]">{T(isID, "Saat model churn ditangguhkan, daftar risiko CRM memakai aturan saja (recency > 90 hari).", "When the churn model is suspended, CRM risk lists fall back to the rule recency > 90 days.")}</p>
      </Card>
      {e && (
        <>
          <Card title={T(isID, "Explainability global (model churn aktif)", "Global explainability")} note={e.explainer_method}>
            <Table rows={e.global} columns={[
              { key: "feature", label: "Feature" },
              { key: "coefficient", label: T(isID, "Koefisien", "Coefficient") },
              { key: "importance", label: T(isID, "Bobot relatif", "Relative weight"), render: (r) => formatPercent(r.importance) },
              { key: "direction", label: T(isID, "Arah", "Direction") },
            ]} />
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title={T(isID, "Kalibrasi (uji out-of-time)", "Calibration (out-of-time test)")}>
              <Table rows={e.calibration} columns={[
                { key: "bin", label: "Bin" }, { key: "jumlah", label: "n", render: (r) => r.jumlah ?? r.n },
                { key: "rata_skor", label: T(isID, "Prediksi rata-rata", "Mean predicted"), render: (r) => formatPercent(r.rata_skor ?? r.mean_predicted) },
                { key: "churn_aktual", label: T(isID, "Churn teramati", "Observed"), render: (r) => formatPercent(r.churn_aktual ?? r.observed_rate) },
              ]} />
            </Card>
            <Card title={T(isID, "Kinerja per segmen", "Segment-level performance")}>
              <Table rows={e.segment_performance} columns={[
                { key: "segmen", label: T(isID, "Segmen", "Segment"), render: (r) => `${String(r.segmen ?? r.segment ?? "").replace("kelompok_", "")} ${r.nilai ?? ""}`.trim() },
                { key: "jumlah", label: "n", render: (r) => r.jumlah ?? r.n },
                { key: "tingkat_churn", label: T(isID, "Tingkat churn", "Churn rate"), render: (r) => formatPercent(r.tingkat_churn) },
                { key: "roc_auc", label: "ROC AUC" },
              ]} />
              {e.leakage_test && <p className="mt-2 text-xs text-[#52677F]">{T(isID, "Uji kebocoran", "Leakage test")}: {e.leakage_test.future_rows_injected ?? ""} {T(isID, "transaksi masa depan disuntikkan,", "future rows injected,")} {e.leakage_test.features_unchanged ? T(isID, "fitur tidak berubah (lolos)", "features unchanged (pass)") : "GAGAL"}</p>}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------- Drift */

function DriftTab({ isID }) {
  const drift = useApi("/api/governance/drift");
  const { notice, busy, run } = useAction();
  const d = drift.data;
  return (
    <Card title={T(isID, "Drift: populasi latih vs populasi skoring", "Drift: training vs scoring population")} note={d ? `PSI · ${T(isID, "peringatan", "warning")} > ${d.thresholds.warning}, alert > ${d.thresholds.alert}` : ""}>
      <ApiState loading={drift.loading} error={drift.error} retry={drift.retry} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Btn disabled={busy} onClick={() => run("/api/governance/drift/run", {}, () => drift.retry())}>{T(isID, "Jalankan pemantauan", "Run monitoring")}</Btn>
        {d?.recent_runs?.[0] && <span className="text-xs text-[#718198]">{T(isID, "Terakhir", "Last")}: {d.recent_runs[0].run_at} · {d.recent_runs[0].alerts} alert</span>}
      </div>
      {notice && <div className="mb-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
      {d && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <MetricCard label={T(isID, "PSI distribusi skor", "Score PSI")} value={d.score_distribution.psi ?? "—"} note={d.score_distribution.status} />
            <MetricCard label={T(isID, "Volume prediksi", "Prediction volume")} value={formatCount(d.prediction_volume)} />
          </div>
          <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-5">
            {["VERY_HIGH", "HIGH", "MEDIUM", "LOW", "NOT_SCORED"].filter((b) => d.band_mix[b] != null).map((b) => (
              <MetricCard key={b} label={b === "NOT_SCORED" ? T(isID, "Tidak diskor (> 180 hari)", "Not scored (> 180 days)") : `Band ${b}`} value={formatCount(d.band_mix[b])} />
            ))}
          </div>
          {d.explanation && (
            <div className="mt-3 rounded-lg border border-[#C7D8E8] bg-[#EDF4FA] p-3 text-sm leading-6 text-[#284A6B]">
              <p><strong>{T(isID, "Apa artinya:", "What it means:")}</strong> {d.explanation.what}</p>
              {d.explanation.why_here && <p className="mt-1"><strong>{T(isID, "Kenapa di sini banyak ALERT:", "Why so many alerts here:")}</strong> {d.explanation.why_here}</p>}
              <p className="mt-1"><strong>{T(isID, "Tindakan:", "Action:")}</strong> {d.explanation.action}</p>
              <p className="mt-1 text-xs">{d.not_scored_note} {T(isID, "Model:", "Model:")} {d.model_id}.</p>
            </div>
          )}
          <div className="mt-3">
            <Table rows={d.features} columns={[
              { key: "feature", label: "Feature" }, { key: "psi", label: "PSI" },
              { key: "status", label: "Status", render: (r) => <StatusBadge value={statusTone(r.status)} label={r.status} /> },
            ]} />
          </div>
          <p className="mt-2 text-xs text-[#718198]">{T(isID, "Populasi skoring dinilai pada hari terakhir data, ketika banyak pelanggan sudah lama tidak bertransaksi; drift besar adalah sinyal nyata untuk ditinjau validator.", "The scoring population is scored on the last data day, when many customers have lapsed; large drift is a real signal for the validator.")}</p>
        </>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- Features */

const EMPTY_FEATURE = { feature_name: "", dtype: "INTEGER", definition: "", data_source: "", calculation: "", time_window: "", missing_treatment: "", allowed_use: "MODEL" };

function FeaturesTab({ isID }) {
  const features = useApi("/api/governance/features");
  const { notice, busy, run } = useAction();
  const [form, setForm] = useState(EMPTY_FEATURE);
  const [leak, setLeak] = useState(null);
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));
  return (
    <div className="space-y-4">
      <Card title={T(isID, "Registri feature (berversi)", "Feature registry (versioned)")} note={T(isID, "Metadata wajib: definisi, sumber, metode, jendela waktu, update terakhir, versi, penanganan nilai kosong.", "Required metadata: definition, source, method, window, last update, version, missing-value treatment.")}>
        <ApiState loading={features.loading} error={features.error} retry={features.retry} />
        <Table rows={features.data?.items} columns={[
          { key: "feature_name", label: "Feature", render: (r) => <><p className="font-medium">{r.feature_name} v{r.version}</p><p className="text-xs text-[#718198]">{r.allowed_use} · {r.owner}</p></> },
          { key: "status", label: "Status", render: (r) => <StatusBadge value={statusTone(r.status)} label={r.status} /> },
          { key: "definition", label: T(isID, "Definisi / metode", "Definition / method"), render: (r) => <><p>{r.definition}</p><p className="font-mono text-xs text-[#718198]">{r.calculation}</p></> },
          { key: "time_window", label: T(isID, "Jendela & nilai kosong", "Window & missing"), render: (r) => <><p>{r.time_window}</p><p className="text-xs text-[#718198]">{r.missing_treatment}</p></> },
          { key: "activated_at", label: T(isID, "Update", "Updated"), render: (r) => r.activated_at?.slice(0, 10) || r.created_at?.slice(0, 10) },
          { key: "act", label: "", render: (r) => r.status === "DRAFT" && <Btn tone="green" disabled={busy} onClick={() => run(`/api/governance/features/${r.feature_name}/${r.version}/activate`, {}, () => features.retry())}>{T(isID, "Aktifkan", "Activate")}</Btn> },
        ]} />
      </Card>
      <Card title={T(isID, "Versi feature baru", "New feature version")} note={T(isID, "Ditolak bila memakai atribut terbatas atau merujuk data setelah tanggal prediksi.", "Refused if it uses a restricted attribute or data after the prediction date.")}>
        <div className="grid gap-3 md:grid-cols-4">
          <Input label="feature_name" value={form.feature_name} onChange={set("feature_name")} placeholder="recency" />
          <Input label={T(isID, "Definisi", "Definition")} value={form.definition} onChange={set("definition")} />
          <Input label={T(isID, "Sumber data", "Data source")} value={form.data_source} onChange={set("data_source")} />
          <Input label={T(isID, "Metode hitung", "Calculation")} value={form.calculation} onChange={set("calculation")} />
          <Input label={T(isID, "Jendela waktu", "Time window")} value={form.time_window} onChange={set("time_window")} />
          <Input label={T(isID, "Nilai kosong", "Missing values")} value={form.missing_treatment} onChange={set("missing_treatment")} />
          <div className="flex items-end"><Btn disabled={busy} onClick={() => run("/api/governance/features", form, () => { setForm(EMPTY_FEATURE); features.retry(); })}>{T(isID, "Simpan sebagai DRAFT", "Save as DRAFT")}</Btn></div>
        </div>
      </Card>
      <Card title={T(isID, "Uji kebocoran point-in-time", "Point-in-time leakage test")} note={T(isID, "Menyuntikkan transaksi bertanggal setelah cutoff ke salinan data, lalu menghitung ulang fitur.", "Injects transactions dated after the cutoff into a scratch copy and recomputes the features.")}>
        <Btn disabled={busy} onClick={() => run("/api/governance/features/leakage-test", {}, (r) => setLeak(r.data))}>{T(isID, "Jalankan uji", "Run test")}</Btn>
        {leak && <p className="mt-2 text-sm">{leak.customers} {T(isID, "pelanggan", "customers")}, {leak.future_rows_injected} {T(isID, "transaksi masa depan disuntikkan", "future rows injected")} → <strong>{leak.features_unchanged ? T(isID, "fitur tidak berubah (LOLOS)", "features unchanged (PASS)") : "GAGAL"}</strong></p>}
      </Card>
      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
    </div>
  );
}

/* ----------------------------------------------------------------- Quality */

function QualityTab({ isID }) {
  const q = useApi("/api/governance/data-quality");
  const { notice, busy, run } = useAction();
  const [reason, setReason] = useState("");
  const d = q.data;
  return (
    <div className="space-y-4">
      <Card title={T(isID, "Metrik kualitas data", "Data-quality metrics")} note={d?.gate_rule}>
        <ApiState loading={q.loading} error={q.error} retry={q.retry} />
        {d && <div className="mb-3"><StatusBadge value={d.gate === "OPEN" ? "ALLOWED" : "BLOCKED"} label={`Gate ${d.gate}`} /></div>}
        <Input label={T(isID, "Alasan pengakuan", "Acknowledgement reason")} value={reason} onChange={setReason} placeholder={T(isID, "mis. data sintetis statis per 29 Jun 2026", "e.g. static synthetic data")} />
        <div className="mt-3">
          <Table rows={d?.metrics} columns={[
            { key: "metric", label: T(isID, "Metrik", "Metric"), render: (r) => <><p className="font-medium">{r.metric}</p><p className="text-xs text-[#718198]">{r.dimension}{r.note ? ` · ${r.note}` : ""}</p></> },
            { key: "value", label: T(isID, "Nilai", "Value") },
            { key: "threshold", label: T(isID, "Ambang", "Threshold"), render: (r) => `${r.comparison} ${r.threshold}` },
            { key: "status", label: "Status", render: (r) => <StatusBadge value={statusTone(r.status)} label={r.acknowledged ? `${r.status} (diakui)` : r.status} /> },
            { key: "ack", label: "", render: (r) => r.status === "QUALITY_WARNING" && !r.acknowledged && <Btn tone="ghost" disabled={busy || reason.trim().length < 5} onClick={() => run("/api/governance/data-quality/acknowledge", { metric: r.metric, reason }, () => q.retry())}>{T(isID, "Akui", "Acknowledge")}</Btn> },
          ]} />
        </div>
        {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
      </Card>
      <Card title={T(isID, "Batch yang dimuat", "Loaded batches")}>
        <Table rows={d?.batches} columns={[
          { key: "source", label: T(isID, "Sumber", "Source") },
          { key: "file", label: T(isID, "Berkas / tabel", "File / table"), render: (r) => r.file_name || r.target_table || r.model_version || r.source_file || "—" },
          { key: "rows", label: T(isID, "Baris", "Rows"), render: (r) => formatCount(r.source_row_count ?? r.rows ?? r.row_count) },
          { key: "sha", label: "SHA-256", render: (r) => <span className="font-mono text-xs">{(r.source_sha256 || r.sha256 || "").slice(0, 12) || "—"}</span> },
          { key: "at", label: T(isID, "Waktu", "At"), render: (r) => String(r.imported_at || r.applied_at || "—").slice(0, 19) },
        ]} />
      </Card>
    </div>
  );
}

/* ----------------------------------------------------------------- Privacy */

function PrivacyTab({ isID }) {
  const restricted = useApi("/api/governance/restricted");
  const rules = useApi("/api/governance/rules");
  const log = useApi("/api/governance/access-log", { limit: 50 });
  const { notice, busy, run } = useAction();
  const [text, setText] = useState("");
  const [term, setTerm] = useState({ term: "", category: "" });
  const [rule, setRule] = useState({ rule_id: "", rule_type: "EXCLUSION", scope: "global", condition_text: "", reason_code: "" });
  const [check, setCheck] = useState(null);
  return (
    <div className="space-y-4">
      <Card title={T(isID, "Atribut terbatas", "Restricted attributes")} note={T(isID, "Ditegakkan di 4 titik: ingestion, definisi feature, definisi aturan, pembangkitan pesan.", "Enforced at 4 points: ingestion, feature definition, rule definition, message generation.")}>
        <ApiState loading={restricted.loading} error={restricted.error} retry={restricted.retry} />
        <div className="flex flex-wrap gap-1">{(restricted.data?.terms || []).map((t) => <span key={t.term} className="rounded bg-[#F1F4F8] px-2 py-1 text-xs">{t.term} <span className="text-[#8290A1]">({t.category})</span></span>)}</div>
        <div className="mt-3 grid gap-3 md:grid-cols-3">
          <Input label={T(isID, "Tambah istilah", "Add term")} value={term.term} onChange={(v) => setTerm((t) => ({ ...t, term: v }))} />
          <Input label={T(isID, "Kategori", "Category")} value={term.category} onChange={(v) => setTerm((t) => ({ ...t, category: v }))} />
          <div className="flex items-end"><Btn tone="ghost" disabled={busy || term.term.length < 2 || term.category.length < 2} onClick={() => run("/api/governance/restricted", term, () => restricted.retry())}>{T(isID, "Tambah", "Add")}</Btn></div>
        </div>
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <Input label={T(isID, "Uji teks pesan", "Test message text")} value={text} onChange={setText} placeholder={T(isID, "mis. promo khusus agama tertentu", "e.g. offer by religion")} />
          <Btn disabled={busy || !text} onClick={() => run("/api/governance/restricted/check", { text, point: "MESSAGE_GENERATION" }, (r) => { setCheck(r.data); restricted.retry(); })}>{T(isID, "Cek", "Check")}</Btn>
          {check && <StatusBadge value={check.blocked ? "BLOCKED" : "ALLOWED"} label={check.blocked ? `Diblokir: ${check.terms.join(", ")}` : T(isID, "Aman", "Clean")} />}
        </div>
        <details className="mt-3 text-sm"><summary className="cursor-pointer font-semibold text-[#1455A0]">{T(isID, "Log pemblokiran", "Block log")} ({restricted.data?.blocks?.length || 0})</summary>
          <Table rows={restricted.data?.blocks} columns={[{ key: "created_at", label: T(isID, "Waktu", "At"), render: (r) => r.created_at.slice(0, 19) }, { key: "entity_id", label: "Entity" }, { key: "detail", label: "Detail", render: (r) => `${r.detail.point}: ${r.detail.terms?.join(", ")}` }]} />
        </details>
      </Card>
      <Card title={T(isID, "Registri aturan kelayakan & kebijakan", "Eligibility & policy rules")} note={rules.data?.precedence}>
        <Table rows={rules.data?.items} columns={[
          { key: "rule_id", label: "Rule", render: (r) => `${r.rule_id} v${r.version}` }, { key: "rule_type", label: T(isID, "Jenis", "Type") },
          { key: "condition_text", label: T(isID, "Kondisi", "Condition") }, { key: "reason_code", label: T(isID, "Kode alasan", "Reason code") },
          { key: "status", label: "Status", render: (r) => <StatusBadge value={statusTone(r.status)} label={r.status} /> },
          { key: "enforced_by", label: T(isID, "Dijalankan oleh", "Enforced by"), render: (r) => <span className="text-xs">{r.enforced_by}</span> },
        ]} />
        <div className="mt-3 grid gap-3 md:grid-cols-4">
          <Input label="rule_id" value={rule.rule_id} onChange={(v) => setRule((r) => ({ ...r, rule_id: v.toUpperCase() }))} placeholder="EXCL_VIP_OPT_OUT" />
          <Input label={T(isID, "Kondisi", "Condition")} value={rule.condition_text} onChange={(v) => setRule((r) => ({ ...r, condition_text: v }))} />
          <Input label={T(isID, "Kode alasan", "Reason code")} value={rule.reason_code} onChange={(v) => setRule((r) => ({ ...r, reason_code: v }))} />
          <div className="flex items-end"><Btn tone="ghost" disabled={busy} onClick={() => run("/api/governance/rules", rule, () => rules.retry())}>{T(isID, "Simpan draf aturan", "Save rule draft")}</Btn></div>
        </div>
      </Card>
      <Card title={T(isID, "Log akses profil pelanggan", "Customer profile access log")} note={log.data?.rule}>
        <Table rows={log.data?.items} columns={[
          { key: "viewed_at", label: T(isID, "Waktu", "At"), render: (r) => r.viewed_at.slice(0, 19) }, { key: "customer_id", label: T(isID, "Pelanggan", "Customer") },
          { key: "view", label: T(isID, "Tampilan", "View") }, { key: "purpose_code", label: T(isID, "Tujuan", "Purpose") },
          { key: "viewed_role", label: T(isID, "Peran", "Role") },
        ]} empty={T(isID, "Belum ada akses tercatat.", "No access yet.")} />
      </Card>
      {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
    </div>
  );
}

/* ---------------------------------------------------------------- Identity */

function IdentityTab({ isID }) {
  const merges = useApi("/api/governance/identity/merges");
  const { notice, busy, run } = useAction();
  const [form, setForm] = useState({ surviving_id: "", absorbed_id: "", reason: "" });
  return (
    <Card title={T(isID, "Merge & unmerge Golden ID", "Merge & unmerge Golden IDs")} note={T(isID, "Before-image disimpan; consent diambil yang paling membatasi; unmerge memulihkan keadaan semula dan dibuktikan dengan hash.", "A before-image is kept; consent resolves to the most restrictive; unmerge restores the state, proven by hash.")}>
      <div className="grid gap-3 md:grid-cols-4">
        <Input label={T(isID, "ID yang bertahan", "Surviving ID")} value={form.surviving_id} onChange={(v) => setForm((f) => ({ ...f, surviving_id: v }))} placeholder="GLD12244" />
        <Input label={T(isID, "ID yang diserap", "Absorbed ID")} value={form.absorbed_id} onChange={(v) => setForm((f) => ({ ...f, absorbed_id: v }))} placeholder="GLD23271" />
        <Input label={T(isID, "Alasan", "Reason")} value={form.reason} onChange={(v) => setForm((f) => ({ ...f, reason: v }))} />
        <div className="flex items-end"><Btn disabled={busy} onClick={() => run("/api/governance/identity/merge", { request_id: newRequestId(), ...form }, () => merges.retry())}>{T(isID, "Merge (hanya CRM)", "Merge (CRM only)")}</Btn></div>
      </div>
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
      <div className="mt-3">
        <Table rows={merges.data?.items} columns={[
          { key: "merge_id", label: "Merge" }, { key: "surviving_id", label: T(isID, "Bertahan", "Surviving") }, { key: "absorbed_id", label: T(isID, "Diserap", "Absorbed") },
          { key: "status", label: "Status", render: (r) => <StatusBadge value={statusTone(r.status)} label={r.status} /> },
          { key: "hash", label: T(isID, "Identik setelah unmerge", "Identical after unmerge"), render: (r) => (r.restored_hash ? (r.restored_hash === r.before_hash ? "✓" : "✗") : "—") },
          { key: "act", label: "", render: (r) => r.status === "MERGED" && <Btn tone="ghost" disabled={busy} onClick={() => run(`/api/governance/identity/merges/${r.merge_id}/unmerge`, { reason: "Koreksi penggabungan" }, () => merges.retry())}>Unmerge</Btn> },
        ]} empty={T(isID, "Belum ada penggabungan.", "No merges yet.")} />
      </div>
    </Card>
  );
}

/* ----------------------------------------------------------------- Revenue */

function RevenueTab({ isID }) {
  const { notice, busy, run } = useAction();
  const [form, setForm] = useState({ transaction_id: "", amount: "", reason: "PARTIAL_REFUND" });
  const [result, setResult] = useState(null);
  return (
    <Card title={T(isID, "Refund & pembatalan", "Refunds & cancellations")} note={T(isID, "Dicatat sebagai baris penyesuaian terpisah; hasil kampanye menampilkan bruto, penyesuaian, dan neto.", "Recorded as separate adjustment lines; campaign results show gross, adjustment and net.")}>
      <div className="grid gap-3 md:grid-cols-4">
        <Input label="transaction_id" value={form.transaction_id} onChange={(v) => setForm((f) => ({ ...f, transaction_id: v }))} />
        <Input label={T(isID, "Jumlah (Rp)", "Amount")} type="number" value={form.amount} onChange={(v) => setForm((f) => ({ ...f, amount: v }))} />
        <label className="grid gap-1 text-xs font-semibold text-[#52677F]">{T(isID, "Jenis", "Type")}
          <select value={form.reason} onChange={(e) => setForm((f) => ({ ...f, reason: e.target.value }))} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal">
            {["PARTIAL_REFUND", "REFUND", "CANCELLATION"].map((o) => <option key={o}>{o}</option>)}
          </select>
        </label>
        <div className="flex items-end"><Btn disabled={busy || !form.transaction_id || !(Number(form.amount) > 0)} onClick={() => run("/api/governance/revenue/adjustments", { request_id: newRequestId(), ...form, amount: Number(form.amount) }, (r) => setResult(r.data))}>{T(isID, "Catat (Sales/CRM)", "Record (Sales/CRM)")}</Btn></div>
      </div>
      {result && <p className="mt-3 text-sm">{T(isID, "Bruto", "Gross")} {formatCurrency(result.gross_revenue)} − {T(isID, "penyesuaian", "adjustment")} {formatCurrency(result.adjustment_amount)} = {T(isID, "neto", "net")} <strong>{formatCurrency(result.net_revenue)}</strong> ({result.conversion_status})</p>}
      {notice && <div className="mt-3"><Notice tone={notice.tone}>{notice.text}</Notice></div>}
    </Card>
  );
}

export default function AiGovernance({ language = "English" }) {
  const isID = language === "Bahasa Indonesia";
  const [tab, setTab] = useState("models");
  const Body = { models: ModelsTab, drift: DriftTab, features: FeaturesTab, quality: QualityTab, privacy: PrivacyTab, identity: IdentityTab, revenue: RevenueTab }[tab];
  return (
    <div className="space-y-5">
      <ModuleIntro
        language={language}
        eyebrow="SYSTEM · AI GOVERNANCE"
        title={isID ? "Tata Kelola AI" : "AI Governance"}
        description={{
          id: "Registri model dan feature, drift, kualitas data, atribut terbatas, log akses, merge identitas, dan refund.",
          en: "Model and feature registries, drift, data quality, restricted attributes, access log, identity merge and refunds.",
        }}
      />
      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button key={t.key} type="button" onClick={() => setTab(t.key)} className={`rounded-full px-4 py-2 text-sm font-semibold ${tab === t.key ? "bg-[#1455A0] text-white" : "border border-[#DCE3EC] bg-white text-[#52677F]"}`}>
            {T(isID, t.id, t.en)}
          </button>
        ))}
      </div>
      <Body isID={isID} />
    </div>
  );
}
