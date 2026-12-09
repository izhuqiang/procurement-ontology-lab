export interface Session {
  subject: string;
  role: string;
  csrf?: string;
}
export interface Env {
  dataset_id: string;
  business_date: string;
  version: string;
  versions: string[];
  activation_seq: number;
  context_rev: number;
  min_as_of: string;
  max_as_of: string;
}
export interface Line {
  dataset_id: string;
  as_of: string;
  version: string;
  order_no: string;
  line_no: number;
  supplier_code: string;
  supplier_name: string;
  unit: string;
  material_code: string;
  ordered_qty: number;
  posted_qty: number;
  first_fulfilled_on: string | null;
  last_receipt_on: string | null;
  delivery_delay_days: number | null;
  fulfilled_on_time: boolean | null;
  followup_overdue_days: number;
  outstanding_qty: number;
  promised_date: string;
  grace_days: number;
  deadline: string;
  eligible: boolean;
  reason: string;
  order_cancelled_on: string | null;
  line_cancelled_on: string | null;
}
export interface Evidence extends Line {
  receipts: {
    receipt_no: string;
    line_no: number;
    posted_on: string;
    qty: number;
    unit: string;
  }[];
}
export interface List {
  items: Line[];
  total: number;
  totals_by_unit: Record<string, number>;
  supplier_groups: { supplier_code: string; name: string }[];
}
export interface Diff {
  added: { before: Line; after: Line }[];
  removed: { before: Line; after: Line }[];
  unchanged_eligible_count: number;
}
export interface Preview {
  evidence: Evidence;
  body: string;
  activation_seq: number;
  context_rev: number;
  confirm_url: string;
}
export interface Draft {
  id: string;
  body: string;
  evidence: Evidence;
  created_at: string;
}
export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: {
      message: string;
      code: string;
      evidence?: Evidence;
      draft_id?: string;
    },
  ) {
    super(detail.message);
  }
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
): Promise<T> {
  const headers: Record<string, string> = {
    "X-CSRF-Token": sessionStorage.getItem("csrf") || "",
  };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const res = await fetch("/api/v1/fulfillment" + path, {
    method,
    headers,
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json();
    if (res.status === 401) window.dispatchEvent(new Event("session-expired"));
    throw new ApiError(res.status, data.error);
  }
  return res.json();
}
export function query(params: Record<string, string | number>) {
  return (
    "?" +
    new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)]))
  );
}
export const reasons: Record<string, string> = {
  ORDER_CANCELLED: "整单已取消",
  LINE_CANCELLED: "订单行已取消",
  FULLY_RECEIVED: "已收齐",
  NOT_YET_DUE: "尚未超过承诺日",
  IN_GRACE_PERIOD: "宽限期内",
  OVERDUE: "已逾期，待催交",
};
