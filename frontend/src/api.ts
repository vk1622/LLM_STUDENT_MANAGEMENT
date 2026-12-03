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

export interface DatabaseSchema {
  database: string;
  tables: DatabaseTable[];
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
  execution: {
    status: string;
    records: Row[];
    columns: string[];
    duration_ms: number;
    validation?: string;
    error?: string;
  };
  analysis: {
    chart?: {
      x: string;
      y: string;
    } | null;
  };
  activities: AgentActivity[];
  follow_up_questions: string[];
  error?: string | null;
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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  const text = await response.text();

  if (!response.ok) {
    let message = text || `Request failed (${response.status})`;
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
      message = text || `Request failed (${response.status})`;
    }
    throw new Error(message);
  }

  if (!text) {
    throw new Error("The server returned an empty response.");
  }

  return JSON.parse(text) as T;
}
