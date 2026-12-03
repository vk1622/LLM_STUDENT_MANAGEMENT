export type Row = Record<string, unknown>;

export interface DatabaseHealth {
  connected: boolean;
  path: string;
  read_only: boolean;
  is_temporary_fixture: boolean;
}

export interface TableSummary {
  name: string;
  row_count: number;
}

export interface DashboardOverview {
  table_count: number;
  record_count: number;
  temporary_fixture: boolean;
  llm_configured: boolean;
  tables: TableSummary[];
  recent_query_activity: Array<{
    question: string;
    timestamp: string;
  }>;
}

export interface DatabaseColumn {
  name: string;
  type: string;
  nullable: boolean;
  primary_key: boolean;
}

export interface DatabaseTable extends TableSummary {
  columns: DatabaseColumn[];
  foreign_keys: Array<{
    column: string;
    references_table: string;
    references_column: string;
  }>;
  preview: Row[];
}

export interface DatabaseRelationship {
  source_table: string;
  source_column: string;
  target_table: string;
  target_column: string;
  kind: "declared" | "inferred";
  confidence: "verified" | "high" | "medium";
  reason: string;
}

export interface DatabaseSchema {
  database: string;
  tables: DatabaseTable[];
  relationships: DatabaseRelationship[];
}

export interface AgentActivity {
  stage: string;
  status: string;
  message: string;
  timestamp: string;
}

export interface QueryResponse {
  question: string;
  answer: string;
  sql: string;
  plan: Array<{ id: string; title: string; question: string }>;
  queries: QueryStep[];
  execution: {
    status: string;
    records: Row[];
    columns: string[];
    duration_ms: number;
    validation?: string;
    error?: string;
  };
  analysis: {
    summary?: Record<string, number>;
    chart?: ChartSpec | null;
    visualizations?: Array<{
      step_id: string;
      title: string;
      chart: ChartSpec | null;
    }>;
    recommendations?: string[];
  };
  activities: AgentActivity[];
  follow_up_questions: string[];
  warnings: string[];
  error?: string | null;
}

export interface ChartSpec {
  type: "bar" | "line" | "pie" | "table" | "kpi";
  x?: string;
  y?: string;
  series?: string;
  title?: string;
  metrics?: Array<{ label: string; value: number }>;
}

export interface QueryStep {
  id: string;
  title: string;
  question: string;
  sql: string;
  status: string;
  execution: QueryResponse["execution"];
  analysis?: {
    summary?: Record<string, number>;
    chart?: ChartSpec | null;
    recommendations?: string[];
  };
}

export interface AnomalyReport {
  method: string;
  anomalies: Array<{
    table: string;
    column: string;
    method: string;
    outlier_count: number;
    sampled_rows: number;
    total_rows: number;
    coverage_complete: boolean;
    lower_bound: number;
    upper_bound: number;
    sample_records: Array<{ record_id: unknown; value: number }>;
  }>;
  columns_scanned: number;
  row_limit: number;
  coverage_note: string;
}

export interface HistoryItem {
  question: string;
  timestamp: string;
  session_id: string;
}

export async function apiGet<T>(path: string): Promise<T> {
  return request<T>(path);
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function apiPostStream(
  path: string,
  body: unknown,
  onActivity: (activity: AgentActivity) => void,
): Promise<QueryResponse> {
  const response = await fetch(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(await responseError(response));
  }
  if (!response.body) {
    throw new Error("The server did not provide an activity stream.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: QueryResponse | undefined;

  const dispatch = (frame: string) => {
    const data = frame
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trimStart())
      .join("\n");
    if (!data) return;

    const event: unknown = JSON.parse(data);
    if (event === null || typeof event !== "object" || !("type" in event)) {
      throw new Error("The server sent an invalid activity event.");
    }
    if (event.type === "activity" && "activity" in event) {
      if (!isAgentActivity(event.activity)) {
        throw new Error("The server sent an invalid activity update.");
      }
      onActivity(event.activity);
    } else if (event.type === "result" && "result" in event) {
      if (!isQueryResponse(event.result)) {
        throw new Error("The server sent an invalid investigation result.");
      }
      result = event.result;
    } else if (event.type === "error" && "message" in event && typeof event.message === "string") {
      throw new Error(event.message);
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done }).replaceAll("\r\n", "\n");
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    frames.forEach(dispatch);
    if (done) break;
  }
  if (buffer.trim()) dispatch(buffer);
  if (!result) {
    throw new Error("The agent activity stream ended without a result.");
  }
  return result;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  const text = await response.text();

  if (!response.ok) {
    throw new Error(await responseErrorText(text, response.status));
  }

  if (!text) {
    throw new Error("The server returned an empty response.");
  }

  return JSON.parse(text) as T;
}

async function responseError(response: Response): Promise<string> {
  return responseErrorText(await response.text(), response.status);
}

function responseErrorText(text: string, status: number): string {
  let message = text || `Request failed (${status})`;
  try {
    const payload: unknown = JSON.parse(text);
    if (
      payload !== null &&
      typeof payload === "object" &&
      "detail" in payload &&
      typeof payload.detail === "string"
    ) {
      message = payload.detail;
    }
  } catch {
    message = text || `Request failed (${status})`;
  }
  return message;
}

function isAgentActivity(value: unknown): value is AgentActivity {
  if (value === null || typeof value !== "object") return false;
  return (
    "stage" in value &&
    typeof value.stage === "string" &&
    "status" in value &&
    typeof value.status === "string" &&
    "message" in value &&
    typeof value.message === "string" &&
    "timestamp" in value &&
    typeof value.timestamp === "string"
  );
}

function isQueryResponse(value: unknown): value is QueryResponse {
  if (value === null || typeof value !== "object") return false;
  return (
    "question" in value &&
    typeof value.question === "string" &&
    "answer" in value &&
    typeof value.answer === "string" &&
    "execution" in value &&
    value.execution !== null &&
    typeof value.execution === "object" &&
    "activities" in value &&
    Array.isArray(value.activities) &&
    "queries" in value &&
    Array.isArray(value.queries)
  );
}
