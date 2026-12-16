import { Fragment, useState } from "react";
import { PhoneCall } from "lucide-react";
import { ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import { MetricCard, Notice, SelectField, StatusBadge } from "../components/WorkflowUi";
import useApi from "../hooks/useApi";
import { postApi } from "../services/api";
import { formatCount, formatCurrency, formatPercent } from "../utils/format";

/*
 * Sales / RM call queue. When a campaign is launched, treatment customers whose
 * NBA action is a retention call (RETENTION_CALL_OFFER) are handed to Sales / RM
 * instead of receiving the campaign message. The RM calls them and records the
 * result here. Control customers never get a task, so the campaign's treatment vs
 * control comparison stays valid.
 */

const T = (isID, id, en) => (isID ? id : en);
const PAGE = 50;

const STATUS_LABEL = {
  OPEN: ["Belum dihubungi", "Not called yet"],
  NO_ANSWER: ["Tidak diangkat", "No answer"],
  CONTACTED: ["Sudah dihubungi", "Contacted"],
};
const STATUS_BADGE = { OPEN: "PENDING", NO_ANSWER: "SUBMITTED", CONTACTED: "EXECUTED" };

const RESULT_LABEL = {
  INTERESTED: ["Tertarik", "Interested"],
  NOT_INTERESTED: ["Tidak tertarik", "Not interested"],
  COMPLAINT: ["Menyampaikan keluhan", "Raised a complaint"],
  DO_NOT_CONTACT: ["Minta tidak dihubungi", "Asked not to be contacted"],
};

function label(map, key, isID) {
  const item = map[key];
  return item ? T(isID, item[0], item[1]) : key || "—";
}

function CallForm({ isID, task, onSaved }) {
  const [status, setStatus] = useState("CONTACTED");
  const [result, setResult] = useState("INTERESTED");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await postApi(`/api/workflow/rm-tasks/${task.task_id}`, {
        status,
        result: status === "CONTACTED" ? result : null,
        note: note.trim(),
      });
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-2 rounded-lg border border-[#D5E5F4] bg-[#F7FAFE] p-3 md:grid-cols-[1fr_1fr_2fr_auto] md:items-end">
      <SelectField label={T(isID, "Status telepon", "Call status")} value={status} onChange={setStatus}
        options={["CONTACTED", "NO_ANSWER"].map((v) => ({ value: v, label: label(STATUS_LABEL, v, isID) }))} />
      {status === "CONTACTED" ? (
        <SelectField label={T(isID, "Hasil", "Result")} value={result} onChange={setResult}
          options={Object.keys(RESULT_LABEL).map((v) => ({ value: v, label: label(RESULT_LABEL, v, isID) }))} />
      ) : <div />}
      <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
        {T(isID, "Catatan telepon", "Call note")}
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)}
          placeholder={T(isID, "mis. Tertarik, akan booking minggu depan", "e.g. Interested, will book next week")}
          className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm font-normal text-[#172033]" />
      </label>
      <button type="button" disabled={busy || note.trim().length < 3} onClick={save}
        className="rounded-md bg-[#16805D] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">
        {T(isID, "Simpan", "Save")}
      </button>
      {error && <div className="md:col-span-4"><Notice tone="error">{error}</Notice></div>}
    </div>
  );
}

export default function RmCallQueue({ language, role, onOpenCustomer }) {
  const isID = language === "Bahasa Indonesia";
  const canRecord = role === "Sales";
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [openTask, setOpenTask] = useState(null);
  const tasks = useApi("/api/workflow/rm-tasks", { status: status || undefined, limit: PAGE, offset });
  const data = tasks.data || {};
  const items = data.items || [];
  const summary = data.summary || { by_status: {}, by_result: {} };
  const byStatus = summary.by_status || {};
  const byResult = summary.by_result || {};

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow="SALES · RM"
        title={T(isID, "Antrean Telepon RM", "RM Call Queue")}
        description={{
          id: "Pelanggan treatment yang aksi NBA-nya telepon retensi diserahkan ke Sales / RM untuk dihubungi secara personal, bukan dikirimi pesan campaign.",
          en: "Treatment customers whose NBA action is a retention call are handed to Sales / RM for a personal call instead of the campaign message.",
        }}
      />

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <MetricCard label={T(isID, "Total tugas", "Total tasks")} value={formatCount(summary.total ?? 0)}
          note={T(isID, "Dari campaign yang sudah di-launch", "From launched campaigns")} />
        <MetricCard tone="accent" label={label(STATUS_LABEL, "OPEN", isID)} value={formatCount(byStatus.OPEN ?? 0)}
          note={T(isID, "Diurutkan dari expected value tertinggi", "Sorted by highest expected value")} />
        <MetricCard label={label(STATUS_LABEL, "NO_ANSWER", isID)} value={formatCount(byStatus.NO_ANSWER ?? 0)}
          note={T(isID, "Bisa dicoba lagi", "Can be retried")} />
        <MetricCard label={label(STATUS_LABEL, "CONTACTED", isID)} value={formatCount(byStatus.CONTACTED ?? 0)}
          note={`${label(RESULT_LABEL, "INTERESTED", isID)} ${formatCount(byResult.INTERESTED ?? 0)} · ${label(RESULT_LABEL, "DO_NOT_CONTACT", isID)} ${formatCount(byResult.DO_NOT_CONTACT ?? 0)}`} />
      </div>

      <Notice>
        {T(isID,
          "Antrean ini hanya berisi grup treatment. Grup control tidak pernah ditelepon, supaya dampak campaign tetap diukur jujur (treatment − control) di Retention Journey langkah 6. Telepon dihitung sebagai kontak komersial: tetap tunduk pada consent, komplain, batas 2 kontak per 14 hari, dan jam tenang saat launch.",
          "This queue only holds the treatment arm. Control customers are never called, so the campaign effect is still measured honestly (treatment − control) in Retention Journey step 6. A call counts as a commercial contact: consent, complaints, the 2-per-14-days cap and quiet hours at launch still apply.")}
        {!canRecord && <> {T(isID, "Hasil telepon dicatat oleh role Sales.", "Call results are recorded by the Sales role.")}</>}
      </Notice>

      <section className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 className="inline-flex items-center gap-2 font-semibold text-[#102A43]">
            <PhoneCall size={16} /> {T(isID, "Daftar tugas telepon", "Call tasks")}
          </h2>
          <div className="w-56">
            <SelectField label="Status" value={status} allLabel={T(isID, "Semua", "All")}
              onChange={(v) => { setStatus(v); setOffset(0); }}
              options={Object.keys(STATUS_LABEL).map((v) => ({ value: v, label: label(STATUS_LABEL, v, isID) }))} />
          </div>
        </div>

        <div className="mt-3">
          <ApiState loading={tasks.loading} error={tasks.error} retry={tasks.retry} language={language}
            empty={tasks.data && !items.length} />
          {tasks.data && !items.length && !tasks.loading && (
            <p className="mt-2 text-sm text-[#718198]">
              {T(isID,
                "Belum ada tugas. Tugas dibuat otomatis saat campaign di-launch di Retention Journey, untuk pelanggan treatment yang aksi NBA-nya telepon retensi.",
                "No tasks yet. Tasks are created when a campaign is launched in Retention Journey, for treatment customers whose NBA action is a retention call.")}
            </p>
          )}
        </div>

        {items.length > 0 && (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[1080px] text-left text-sm">
              <thead className="bg-[#F7F9FC] text-xs font-semibold uppercase tracking-wide text-[#5A6B80]">
                <tr>
                  <th className="px-3 py-2">{T(isID, "Pelanggan", "Customer")}</th>
                  <th className="px-3 py-2">{T(isID, "Cabang terakhir", "Last branch")}</th>
                  <th className="px-3 py-2">{T(isID, "Risiko churn", "Churn risk")}</th>
                  <th className="px-3 py-2">{T(isID, "Expected value", "Expected value")}</th>
                  <th className="px-3 py-2">{T(isID, "Batas insentif", "Incentive cap")}</th>
                  <th className="px-3 py-2">{T(isID, "Campaign / penawaran", "Campaign / offer")}</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">{T(isID, "Hasil", "Result")}</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody>
                {items.map((t) => (
                  <Fragment key={t.task_id}>
                  <tr className="border-t border-[#E3E8EF] align-top">
                    <td className="px-3 py-2">
                      {onOpenCustomer && t.golden_customer_id ? (
                        <button type="button" onClick={() => onOpenCustomer(t.golden_customer_id)}
                          className="text-left font-semibold text-[#1455A0] hover:underline">{t.customer_name || t.crm_customer_id}</button>
                      ) : <span className="font-semibold text-[#102A43]">{t.customer_name || t.crm_customer_id}</span>}
                      <p className="font-mono text-xs text-[#8290A1]">{t.crm_customer_id}</p>
                    </td>
                    <td className="px-3 py-2">{t.branch_name || "—"}</td>
                    <td className="px-3 py-2">{t.churn_score == null ? "—" : formatPercent(t.churn_score)}
                      <p className="text-xs text-[#8290A1]">{t.churn_band || ""}</p></td>
                    <td className="px-3 py-2">{t.expected_value == null ? "—" : formatCurrency(t.expected_value)}</td>
                    <td className="px-3 py-2">{t.incentive_value == null ? "—" : formatCurrency(t.incentive_value)}</td>
                    <td className="px-3 py-2">{t.campaign_name || t.campaign_id}
                      <p className="text-xs text-[#8290A1]">{t.offer_name || ""}</p></td>
                    <td className="px-3 py-2"><StatusBadge value={STATUS_BADGE[t.status]} label={label(STATUS_LABEL, t.status, isID)} /></td>
                    <td className="px-3 py-2">{t.result ? label(RESULT_LABEL, t.result, isID) : "—"}
                      {t.note && <p className="text-xs text-[#8290A1]">“{t.note}”</p>}</td>
                    <td className="px-3 py-2">
                      {canRecord && t.status !== "CONTACTED" && (
                        <button type="button" onClick={() => setOpenTask(openTask === t.task_id ? null : t.task_id)}
                          className="rounded-md border border-[#DCE3EC] px-3 py-1.5 text-xs font-semibold text-[#1455A0]">
                          {openTask === t.task_id ? T(isID, "Tutup", "Close") : T(isID, "Catat telepon", "Record call")}
                        </button>
                      )}
                    </td>
                  </tr>
                  {openTask === t.task_id && (
                    <tr>
                      <td colSpan={9} className="px-3 pb-3">
                        <CallForm isID={isID} task={t} onSaved={() => { setOpenTask(null); tasks.retry(); }} />
                      </td>
                    </tr>
                  )}
                  </Fragment>
                ))}
              </tbody>
            </table>
            <div className="mt-3 flex items-center justify-between text-xs text-[#718198]">
              <span>{formatCount(data.total)} {T(isID, "tugas", "tasks")}</span>
              <div className="flex gap-2">
                <button type="button" disabled={offset === 0} onClick={() => setOffset((v) => Math.max(0, v - PAGE))}
                  className="rounded-md border border-[#DCE3EC] px-3 py-1.5 disabled:opacity-40">{T(isID, "Sebelumnya", "Previous")}</button>
                <button type="button" disabled={data.total == null || offset + PAGE >= data.total} onClick={() => setOffset((v) => v + PAGE)}
                  className="rounded-md border border-[#DCE3EC] px-3 py-1.5 disabled:opacity-40">{T(isID, "Berikutnya", "Next")}</button>
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
