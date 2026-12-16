import { useEffect, useState } from "react";
import { Megaphone, Rocket } from "lucide-react";
import { ApiState } from "../components/ApiData";
import ModuleIntro from "../components/ModuleIntro";
import { MetricCard, Notice, SelectField, StatusBadge } from "../components/WorkflowUi";
import {
  ACTION_OPTIONS,
  CHANNEL_OPTIONS,
  LIFECYCLE_OPTIONS,
  TIER_OPTIONS,
  newRequestId,
} from "../data/workflowOptions";
import { FlowSteps } from "./CrmInsights";
import { AudienceLog, MessageStep, ResultSummary, RiskListsPanel } from "../components/RiskFlow";
import useApi from "../hooks/useApi";
import { postApi } from "../services/api";
import { formatCount, formatCurrency } from "../utils/format";

const EMPTY_FORM = {
  name: "",
  objective: "",
  message: "",
  offer: "",
  selected_action: "RETENTION_OUTREACH",
  recommended_channel: "WhatsApp",
  lifecycle_status: "",
  clv_tier: "",
  propensity_field: "",
  min_propensity: "",
  max_audience: 1000,
  control_share: 0.2,
  random_seed: 42,
  measurement_start: "",
  measurement_end: "",
};

function targetFrom(form) {
  const target = {};
  ["selected_action", "recommended_channel", "lifecycle_status", "clv_tier", "propensity_field"].forEach((key) => {
    if (form[key]) target[key] = form[key];
  });
  if (form.propensity_field && form.min_propensity !== "") target.min_propensity = Number(form.min_propensity);
  return target;
}

function TextField({ label, value, onChange, type = "text", ...rest }) {
  return (
    <label className="grid gap-1.5 text-xs font-semibold text-[#52677F]">
      {label}
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)} className="rounded-md border border-[#DCE3EC] bg-white px-3 py-2.5 text-sm font-normal text-[#172033]" {...rest} />
    </label>
  );
}

function CampaignCard({ campaign, isID, onChanged, isMarketing, onNavigate }) {
  const [comment, setComment] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const arms = Object.fromEntries((campaign.arms || []).map((arm) => [arm.arm, arm]));

  async function act(path, body) {
    setBusy(true);
    setMessage(null);
    try {
      const result = await postApi(`/api/workflow/campaigns/${campaign.campaign_id}/${path}`, body);
      const execution = result.data?.execution;
      setMessage({
        tone: "success",
        text: execution
          ? `${result.message} ${isID ? "Dieksekusi" : "Executed"}: ${execution.executed}, ${isID ? "diblokir" : "blocked"}: ${execution.blocked}.`
          : result.message,
      });
      setComment("");
      onChanged();
    } catch (error) {
      setMessage({ tone: "error", text: error.message });
    } finally {
      setBusy(false);
    }
  }

  const target = campaign.target || {};
  return (
    <article className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="font-mono text-xs text-[#718198]">{campaign.campaign_id}</p>
          <h3 className="text-lg font-semibold text-[#102A43]">{campaign.name}</h3>
          <p className="mt-1 text-sm text-[#52677F]">{campaign.objective}</p>
        </div>
        <StatusBadge value={campaign.status} />
      </div>
      <div className="mt-3 grid gap-3 text-sm text-[#52677F] md:grid-cols-2">
        <div>
          <p><strong>{isID ? "Sumber audiens" : "Audience source"}:</strong> {target.crm_customer_ids
            ? `${isID ? "Daftar risiko CRM" : "CRM risk list"} ${target.risk_list_id || ""} · ${formatCount(target.crm_customer_ids.length)} ${isID ? "pelanggan lolos consent, frekuensi & komplain" : "customers passed consent, frequency & complaint checks"} · ${target.preferred_channel || ""}`
            : Object.entries(target).map(([k, v]) => `${k}=${v}`).join(", ") || "—"}</p>
          {campaign.offer && <p className="mt-1"><strong>{isID ? "Penawaran" : "Offer"}:</strong> {campaign.offer}</p>}
          <p className="mt-1"><strong>{isID ? "Holdout kontrol" : "Control holdout"}:</strong> {(campaign.control_share * 100).toFixed(0)}% · seed {campaign.random_seed}</p>
          <p className="mt-1"><strong>{isID ? "Jendela pengukuran" : "Measurement window"}:</strong> {campaign.measurement_start || (isID ? "mulai saat launch" : "starts at launch")} → {campaign.measurement_end || "+30d"}</p>
        </div>
        <div className="grid grid-cols-2 gap-2">
          {["TREATMENT", "CONTROL"].map((name) => (
            <div key={name} className="rounded-lg bg-[#F7F9FC] p-3">
              <StatusBadge value={name} />
              <p className="mt-2 text-xl font-semibold text-[#102A43]">{arms[name] ? formatCount(arms[name].customers) : "—"}</p>
              <p className="text-xs">{isID ? "Dieksekusi" : "Executed"}: {arms[name] ? formatCount(arms[name].executed) : "—"} · {isID ? "Diblokir" : "Blocked"}: {arms[name] ? formatCount(arms[name].blocked) : "—"}</p>
              <p className="text-xs">EV: {arms[name] ? formatCurrency(arms[name].expected_value) : "—"}</p>
            </div>
          ))}
        </div>
      </div>

      <MessageStep key={`${campaign.campaign_id}:${campaign.message_status}:${campaign.updated_at}`} isID={isID} campaign={campaign} onChanged={onChanged} canEdit={isMarketing} />

      <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-[#718198]">
        {isID ? "Langkah 5 · Treatment vs kontrol → persetujuan penyetuju kedua Marketing → launch" : "Step 5 · Treatment vs control → second Marketing reviewer → launch"}
      </p>
      <div className="mt-2 flex flex-wrap items-end gap-2">
        {isMarketing && (campaign.status === "DRAFT" || campaign.status === "REJECTED") && (
          <>
            <button type="button" disabled={busy || !["APPROVED", "MANUAL"].includes(campaign.message_status)} onClick={() => act("submit")} className="rounded-md bg-[#1455A0] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
              {isID ? "Ajukan: bagi treatment / kontrol" : "Submit: split treatment / control"}
            </button>
            {!["APPROVED", "MANUAL"].includes(campaign.message_status) && (
              <span className="text-xs text-[#B45309]">{isID ? "Setujui pesan dulu di langkah 4." : "Approve the message in step 4 first."}</span>
            )}
          </>
        )}
        {campaign.status === "SUBMITTED" && isMarketing && (
          <>
            <label className="grid min-w-48 gap-1.5 text-xs font-semibold text-[#52677F]">
              {isID ? "Nama penyetuju kedua" : "Second reviewer name"}
              <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} maxLength={80} placeholder={isID ? "bukan pembuat campaign" : "not the campaign creator"} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal" />
            </label>
            <label className="grid min-w-60 flex-1 gap-1.5 text-xs font-semibold text-[#52677F]">
              {isID ? "Komentar reviewer" : "Reviewer comment"}
              <input value={comment} onChange={(e) => setComment(e.target.value)} className="rounded-md border border-[#DCE3EC] px-3 py-2 text-sm font-normal" />
            </label>
            <button type="button" disabled={busy || comment.trim().length < 3 || reviewer.trim().length < 3} onClick={() => act("review", { approve: true, comment, reviewer_name: reviewer.trim() })} className="rounded-md bg-[#16805D] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
              {isID ? "Setujui" : "Approve"}
            </button>
            <button type="button" disabled={busy || comment.trim().length < 3 || reviewer.trim().length < 3} onClick={() => act("review", { approve: false, comment, reviewer_name: reviewer.trim() })} className="rounded-md bg-[#B42318] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
              {isID ? "Tolak" : "Reject"}
            </button>
          </>
        )}
        {campaign.status === "APPROVED" && isMarketing && (
          <button type="button" disabled={busy} onClick={() => act("launch")} className="inline-flex items-center gap-1.5 rounded-md bg-[#16805D] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
            <Rocket size={15} /> {isID ? "Launch (catat eksekusi treatment)" : "Launch (record treatment executions)"}
          </button>
        )}
        {campaign.status === "LAUNCHED" && isMarketing && (
          <button type="button" disabled={busy} onClick={() => act("close", { status: "COMPLETED" })} className="rounded-md border border-[#DCE3EC] px-4 py-2 text-sm font-semibold text-[#102A43] disabled:opacity-40">
            {isID ? "Tandai selesai" : "Mark completed"}
          </button>
        )}
        {isMarketing && ["DRAFT", "SUBMITTED", "REJECTED", "APPROVED"].includes(campaign.status) && (
          <button type="button" disabled={busy} onClick={() => act("close", { status: "CANCELLED" })} className="rounded-md border border-[#F5C2C0] px-4 py-2 text-sm font-semibold text-[#B42318] disabled:opacity-40">
            {isID ? "Batalkan" : "Cancel"}
          </button>
        )}
      </div>
      {message && <div className="mt-3"><Notice tone={message.tone}>{message.text}</Notice></div>}

      {["LAUNCHED", "COMPLETED"].includes(campaign.status) && (
        <ResultSummary isID={isID} campaignId={campaign.campaign_id} onNavigate={onNavigate} />
      )}

      {["SUBMITTED", "APPROVED", "LAUNCHED", "COMPLETED"].includes(campaign.status) && (
        <AudienceLog isID={isID} campaignId={campaign.campaign_id} />
      )}

      <details className="mt-4 text-xs text-[#52677F]">
        <summary className="cursor-pointer font-semibold">{isID ? "Langkah 7 · Audit trail" : "Step 7 · Audit trail"}</summary>
        <ul className="mt-2 space-y-1">
          {(campaign.events || []).map((event) => (
            <li key={event.event_id}>
              {event.created_at.slice(0, 19).replace("T", " ")} · <strong>{event.action}</strong> · {event.actor_role}
              {event.detail?.comment ? ` — ${event.detail.comment}` : ""}
            </li>
          ))}
        </ul>
      </details>
    </article>
  );
}

export default function CampaignWorkflow({ language = "English", onNavigate, role = "Marketing" }) {
  const isID = language === "Bahasa Indonesia";
  const isMarketing = role === "Marketing";
  const [form, setForm] = useState(EMPTY_FORM);
  const [preview, setPreview] = useState(null);
  const [message, setMessage] = useState(null);
  const [statusFilter, setStatusFilter] = useState("");
  const campaigns = useApi("/api/workflow/campaigns", { status: statusFilter });
  const items = campaigns.data?.items || [];

  const set = (key) => (value) => setForm((current) => ({ ...current, [key]: value }));

  const targetKey = JSON.stringify([targetFrom(form), form.max_audience]);
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      const [target, maxAudience] = JSON.parse(targetKey);
      postApi("/api/workflow/campaigns/preview", target, { max_audience: maxAudience })
        .then((result) => active && setPreview(result.data))
        .catch(() => active && setPreview(null));
    }, 400);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [targetKey]);

  async function create(event) {
    event.preventDefault();
    setMessage(null);
    try {
      const result = await postApi("/api/workflow/campaigns", {
        request_id: newRequestId(),
        name: form.name,
        objective: form.objective,
        message: form.message.trim() || null,
        offer: form.offer || null,
        target: targetFrom(form),
        max_audience: Number(form.max_audience),
        control_share: Number(form.control_share),
        random_seed: Number(form.random_seed),
        measurement_start: form.measurement_start || null,
        measurement_end: form.measurement_end || null,
      });
      setMessage({ tone: "success", text: `${result.message} (${result.data.campaign_id})` });
      setForm(EMPTY_FORM);
      campaigns.retry();
    } catch (error) {
      setMessage({ tone: "error", text: error.message });
    }
  }

  const counts = items.reduce((acc, item) => ({ ...acc, [item.status]: (acc[item.status] || 0) + 1 }), {});

  return (
    <div className="space-y-6">
      <ModuleIntro
        language={language}
        eyebrow={isMarketing ? "MARKETING · KAMPANYE" : "CRM · PERSETUJUAN KAMPANYE"}
        title={isID ? "Persetujuan Kampanye" : "Campaign Approval"}
        description={isMarketing ? {
          id: "Daftar risiko dari CRM → cek consent, frekuensi & komplain → draf pesan AI disetujui/ditolak → treatment vs kontrol → persetujuan penyetuju kedua Marketing → launch → hasil → audit. Untuk demo satu sesi, pakai menu Retention Journey.",
          en: "CRM risk list → consent, frequency & complaint check → AI draft approved/rejected → treatment vs control → second Marketing reviewer → launch → results → audit. For a one-session demo, use Retention Journey.",
        } : {
          id: "CRM menyetujui atau menolak kampanye yang diajukan Marketing. Kampanye dijalankan oleh Marketing.",
          en: "CRM approves or rejects campaigns submitted by Marketing. Marketing runs the campaign.",
        }}
      />
      <FlowSteps isID={isID} onNavigate={onNavigate} current="Campaign Approval" role={role} />

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-5">
        {["DRAFT", "SUBMITTED", "APPROVED", "LAUNCHED", "COMPLETED"].map((status) => (
          <MetricCard key={status} label={status} value={formatCount(counts[status] || 0)} />
        ))}
      </div>

      {isMarketing && <RiskListsPanel isID={isID} onCampaignCreated={() => campaigns.retry()} />}

      {isMarketing && (
      <details className="rounded-xl border border-[#E3E8EF] bg-white p-5 shadow-sm">
        <summary className="flex cursor-pointer items-center gap-2">
          <Megaphone size={19} className="text-[#1455A0]" />
          <h2 className="font-semibold text-[#102A43]">{isID ? "Lanjutan: kampanye dari filter NBA" : "Advanced: campaign from NBA filters"}</h2>
        </summary>
        <form onSubmit={create} className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          <TextField label={isID ? "Nama kampanye" : "Campaign name"} value={form.name} onChange={set("name")} required minLength={3} />
          <TextField label={isID ? "Tujuan" : "Objective"} value={form.objective} onChange={set("objective")} required minLength={3} />
          <TextField label={isID ? "Penawaran" : "Offer"} value={form.offer} onChange={set("offer")} placeholder="Diskon 15%" />
          <TextField label={isID ? "Maks. audiens" : "Max audience"} type="number" min={1} max={20000} value={form.max_audience} onChange={set("max_audience")} />
          <label className="grid gap-1.5 text-xs font-semibold text-[#52677F] md:col-span-2 xl:col-span-4">
            {isID ? "Isi pesan (opsional — kosongkan untuk draf AI)" : "Message (optional — leave empty for an AI draft)"}
            <textarea value={form.message} onChange={(e) => set("message")(e.target.value)} className="min-h-16 rounded-md border border-[#DCE3EC] px-3 py-2.5 text-sm font-normal" />
          </label>
          <SelectField label={isID ? "Aksi NBA" : "NBA action"} value={form.selected_action} onChange={set("selected_action")} options={ACTION_OPTIONS} />
          <SelectField label="Channel" value={form.recommended_channel} onChange={set("recommended_channel")} allLabel={isID ? "Semua" : "All"} options={CHANNEL_OPTIONS} />
          <SelectField label="Lifecycle" value={form.lifecycle_status} onChange={set("lifecycle_status")} allLabel={isID ? "Semua" : "All"} options={LIFECYCLE_OPTIONS} />
          <SelectField label="CLV tier" value={form.clv_tier} onChange={set("clv_tier")} allLabel={isID ? "Semua" : "All"} options={TIER_OPTIONS} />
          <SelectField label={isID ? "Filter propensity" : "Propensity filter"} value={form.propensity_field} onChange={set("propensity_field")} allLabel={isID ? "Tidak dipakai" : "Not used"} options={[{ value: "repeat_buy", label: "Repeat buy" }, { value: "winback", label: "Winback" }, { value: "high_value", label: "High value" }]} />
          <TextField label={isID ? "Skor propensity minimum" : "Minimum propensity"} type="number" step="0.05" min={0} max={1} value={form.min_propensity} onChange={set("min_propensity")} disabled={!form.propensity_field} />
          <TextField label={isID ? "Porsi kontrol (0–0,5)" : "Control share (0–0.5)"} type="number" step="0.05" min={0} max={0.5} value={form.control_share} onChange={set("control_share")} />
          <TextField label="Random seed" type="number" min={0} value={form.random_seed} onChange={set("random_seed")} />
          <TextField label={isID ? "Mulai pengukuran (opsional)" : "Measurement start (optional)"} type="date" value={form.measurement_start} onChange={set("measurement_start")} />
          <TextField label={isID ? "Akhir pengukuran (opsional)" : "Measurement end (optional)"} type="date" value={form.measurement_end} onChange={set("measurement_end")} />
          <div className="md:col-span-2 xl:col-span-2">
            {preview && (
              <Notice>
                {isID
                  ? `${formatCount(preview.matching_decisions)} keputusan cocok → audiens ${formatCount(preview.audience_size)}. Dari sampel ${formatCount(preview.policy_sample_size)}, ${formatCount(preview.policy_allowed_in_sample)} lolos kebijakan kontak sekarang.`
                  : `${formatCount(preview.matching_decisions)} matching decisions → audience ${formatCount(preview.audience_size)}. Of a ${formatCount(preview.policy_sample_size)} sample, ${formatCount(preview.policy_allowed_in_sample)} pass the contact policy now.`}
                {Object.keys(preview.blocked_in_sample_by || {}).length > 0 && (
                  <span> {isID ? "Diblokir" : "Blocked"}: {Object.entries(preview.blocked_in_sample_by).map(([k, v]) => `${k} ${v}`).join(", ")}.</span>
                )}
              </Notice>
            )}
          </div>
          <div className="flex items-end">
            <button type="submit" className="rounded-md bg-[#1455A0] px-4 py-2.5 text-sm font-semibold text-white">
              {isID ? "Simpan sebagai draft" : "Save as draft"}
            </button>
          </div>
        </form>
        {message && <div className="mt-3"><Notice tone={message.tone}>{message.text}</Notice></div>}
      </details>
      )}

      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 className="text-lg font-semibold text-[#102A43]">{isID ? "Daftar kampanye" : "Campaigns"}</h2>
          <div className="w-56">
            <SelectField label="Status" value={statusFilter} onChange={setStatusFilter} allLabel={isID ? "Semua" : "All"} options={["DRAFT", "SUBMITTED", "APPROVED", "REJECTED", "LAUNCHED", "COMPLETED", "CANCELLED"]} />
          </div>
        </div>
        <ApiState loading={campaigns.loading} error={campaigns.error} retry={campaigns.retry} empty={campaigns.data && !items.length} language={language} />
        {items.map((campaign) => (
          <CampaignCard key={campaign.campaign_id} campaign={campaign} isID={isID} onChanged={campaigns.retry} isMarketing={isMarketing} onNavigate={onNavigate} />
        ))}
      </section>
    </div>
  );
}
