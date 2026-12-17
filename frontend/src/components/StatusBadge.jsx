const VARIANT_CONFIG = {
  demonstrated: { cls: "badge-green", icon: "check", label: "Demonstrated" },
  CONFIRMED: { cls: "badge-green", icon: "check", label: "Confirmed" },
  PASS: { cls: "badge-green", icon: "check", label: "Pass" },
  SATISFIED: { cls: "badge-green", icon: "check", label: "Satisfied" },
  RESOLVED: { cls: "badge-green", icon: "check", label: "Resolved" },
  ok: { cls: "badge-green", icon: "check", label: "API Online" },
  partially_demonstrated: { cls: "badge-amber", icon: "alert", label: "Partial Mastery" },
  insufficient_evidence: { cls: "badge-amber", icon: "alert", label: "Insufficient Evidence" },
  FOLLOWUP_REQUIRED: { cls: "badge-amber", icon: "alert", label: "Follow-up Required" },
  PENDING_PROBE: { cls: "badge-amber", icon: "alert", label: "Queued Next" },
  FOLLOWUP_TRACE: { cls: "badge-amber", icon: "alert", label: "FOLLOWUP_TRACE" },
  human_review_required: { cls: "badge-amber", icon: "alert", label: "Human Review" },
  OVERRIDDEN: { cls: "badge-amber", icon: "alert", label: "Overridden" },
  not_yet_demonstrated: { cls: "badge-red", icon: "cross", label: "Not Yet Demonstrated" },
  FAIL: { cls: "badge-red", icon: "cross", label: "Fail" },
  MISSES: { cls: "badge-red", icon: "cross", label: "Misses" },
  offline: { cls: "badge-red", icon: "cross", label: "API Offline" },
  COUNTERFACTUAL: { cls: "badge-neutral", icon: "code", label: "COUNTERFACTUAL" },
  UNTESTED: { cls: "badge-neutral", icon: "code", label: "Untested" },
};

function BadgeIcon({ kind }) {
  if (kind === "check") {
    return (
      <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <path
          d="M3.5 8.5L6.5 11.5L12.5 4.5"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  if (kind === "alert") {
    return (
      <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <path
          d="M8 2.5L14 13H2L8 2.5Z"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
        <path d="M8 6.5V9.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        <circle cx="8" cy="11.3" r="0.8" fill="currentColor" />
      </svg>
    );
  }
  if (kind === "cross") {
    return (
      <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <path
          d="M4.5 4.5L11.5 11.5M11.5 4.5L4.5 11.5"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        />
      </svg>
    );
  }
  return (
    <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <circle cx="8" cy="8" r="5" stroke="currentColor" strokeWidth="1.7" />
    </svg>
  );
}

export default function StatusBadge({ status, labelOverride = null }) {
  const cfg = VARIANT_CONFIG[status] || {
    cls: "badge-neutral",
    icon: "code",
    label: status || "Unknown",
  };
  return (
    <span className={`badge ${cfg.cls}`}>
      <BadgeIcon kind={cfg.icon} />
      <span>{labelOverride || cfg.label}</span>
    </span>
  );
}
