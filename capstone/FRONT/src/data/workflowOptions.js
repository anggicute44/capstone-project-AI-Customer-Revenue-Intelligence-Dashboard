export function newRequestId() {
  if (typeof globalThis.crypto?.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  throw new Error("This browser cannot create a secure request ID.");
}

export const ACTION_OPTIONS = ["CROSS_SELL", "UPSELL", "RETENTION_OUTREACH", "COMPLAINT_RESOLUTION"];
export const CHANNEL_OPTIONS = ["WhatsApp", "Email", "SMS", "Push Notification", "Relationship-Manager Task"];
export const LIFECYCLE_OPTIONS = ["Active Customers", "Loyal Customers", "At Risk Customers", "Dormant Customers", "New Customers", "Reactivated Customers"];
export const TIER_OPTIONS = ["Platinum", "Gold", "Silver", "Bronze"];
