import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  apiGet,
  apiPost,
  type AgentActivity,
  type DashboardOverview,
  type DatabaseHealth,
  type DatabaseSchema,
  type DatabaseTable,
  type HistoryItem,
  type QueryResponse,
  type Row,
} from "./api";

type PageId =
  | "overview"
  | "workspace"
  | "analytics"
  | "database"
  | "activity"
  | "history"
  | "settings";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  result?: QueryResponse;
}

const navigation: Array<{ id: PageId; label: string; icon: string }> = [
  { id: "overview", label: "Overview", icon: "OV" },
  { id: "workspace", label: "AI workspace", icon: "AI" },
  { id: "analytics", label: "Analytics", icon: "AN" },
  { id: "database", label: "Database explorer", icon: "DB" },
  { id: "activity", label: "Agent activity", icon: "AG" },
  { id: "history", label: "Query history", icon: "HI" },
  { id: "settings", label: "Settings", icon: "ST" },
];

const pageCopy: Record<PageId, { title: string; description: string }> = {
  overview: {
    title: "Overview",
    description: "A clear snapshot of your data and recent activity.",
  },
  workspace: {
    title: "AI workspace",
    description: "Ask questions in plain language and inspect the results.",
  },
  analytics: {
    title: "Analytics",
    description: "Explore table previews and visualize numeric fields.",
  },
  database: {
    title: "Database explorer",
    description: "Browse tables, columns, relationships, and sample rows.",
  },
  activity: {
    title: "Agent activity",
    description: "Follow the steps from your latest investigation.",
  },
  history: {
    title: "Query history",
    description: "Review questions submitted to this application.",
  },
  settings: {
    title: "Settings",
    description: "Check database connectivity and model configuration.",
  },
};

function messageFrom(error: unknown): string {
  return error instanceof Error ? error.message : "An unexpected error occurred.";
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat().format(value);
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

function DataTable({
  rows,
  label,
  emptyMessage = "No records to show.",
}: {
  rows: Row[];
  label: string;
  emptyMessage?: string;
}) {
  if (rows.length === 0) {
    return <EmptyState message={emptyMessage} />;
  }

  const columns = Object.keys(rows[0] ?? {});

  return (
    <div className="table-scroll">
      <table aria-label={label}>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col">
                {column.replaceAll("_", " ")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={String(row.id ?? row.query_id ?? index)}>
              {columns.map((column) => (
                <td key={column}>{displayValue(row[column])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EmptyState({ message }: { message: string }) {
  return <div className="empty-state">{message}</div>;
}

function LoadingState({ label = "Loading workspace…" }: { label?: string }) {
  return (
    <div className="loading-state" role="status">
      <span className="spinner" />
      {label}
    </div>
  );
}

function ErrorBanner({ message }: { message: string }) {
  return (
    <div className="error-banner" role="alert">
      <span className="error-mark">!</span>
      <span>{message}</span>
    </div>
  );
}

function BarChart({ rows, x, y }: { rows: Row[]; x: string; y: string }) {
  const points = rows
    .map((row, index) => ({
      label: displayValue(row[x] ?? `Row ${index + 1}`),
      value: Number(row[y]),
    }))
    .filter((point) => Number.isFinite(point.value))
    .slice(0, 10);

  if (points.length === 0) return null;

  const maximum = Math.max(...points.map((point) => Math.abs(point.value)), 1);

  return (
    <div className="chart-card">
      <div className="section-title compact">
        <div>
          <h3>{y.replaceAll("_", " ")}</h3>
          <p>Preview of {x.replaceAll("_", " ")} by {y.replaceAll("_", " ")}</p>
        </div>
      </div>
      <div className="bar-chart" role="img" aria-label={`${y} chart by ${x}`}>
        {points.map((point, index) => (
          <div className="bar-column" key={`${point.label}-${index}`} title={`${point.label}: ${point.value}`}>
            <span className="bar-value">{formatNumber(point.value)}</span>
            <div className="bar-track">
              <div
                className="bar-fill"
                style={{ height: `${Math.max((Math.abs(point.value) / maximum) * 100, 4)}%` }}
              />
            </div>
            <span className="bar-label">{point.label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function ActivityList({ activities }: { activities: AgentActivity[] }) {
  if (activities.length === 0) {
    return <EmptyState message="Ask a question in the AI workspace to see the agent timeline." />;
  }

  return (
    <ol className="timeline">
      {activities.map((activity, index) => (
        <li className="timeline-item" key={`${activity.stage}-${index}`}>
          <span className={`timeline-dot ${activity.status === "error" ? "failed" : ""}`} />
          <div className="timeline-content">
            <div className="timeline-heading">
              <strong>{activity.stage}</strong>
              <span className="status-tag">{activity.status}</span>
            </div>
            <p>{activity.message}</p>
            <time>{formatDate(activity.timestamp)}</time>
          </div>
        </li>
      ))}
    </ol>
  );
}

function App() {
  const [page, setPage] = useState<PageId>("overview");
  const [sessionId] = useState(() => window.crypto.randomUUID());
  const [health, setHealth] = useState<DatabaseHealth | null>(null);
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState("");
  const [pageLoading, setPageLoading] = useState(false);
  const [pageError, setPageError] = useState("");
  const [schema, setSchema] = useState<DatabaseSchema | null>(null);
  const [activities, setActivities] = useState<AgentActivity[]>([]);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [databaseStatus, setDatabaseStatus] = useState<DatabaseHealth | null>(null);
  const [selectedTable, setSelectedTable] = useState("");
  const [selectedColumn, setSelectedColumn] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [queryError, setQueryError] = useState("");

  useEffect(() => {
    let active = true;
    apiGet<DatabaseHealth>("/api/health")
      .then((data) => {
        if (active) setHealth(data);
      })
      .catch((error: unknown) => {
        if (active) setPageError(messageFrom(error));
      });

    apiGet<DashboardOverview>("/api/dashboard/overview")
      .then((data) => {
        if (active) {
          setOverview(data);
          setOverviewError("");
        }
      })
      .catch((error: unknown) => {
        if (active) setOverviewError(messageFrom(error));
      })
      .finally(() => {
        if (active) setOverviewLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const loadPageData = async () => {
      if (page === "overview" || page === "workspace") {
        setPageLoading(false);
        setPageError("");
        return;
      }

      setPageLoading(true);
      setPageError("");
      try {
        if (page === "analytics" || page === "database") {
          setSchema(await apiGet<DatabaseSchema>("/api/database/schema"));
        } else if (page === "activity") {
          const response = await apiGet<{ activities: AgentActivity[] }>(
            `/api/agent/activity/${encodeURIComponent(sessionId)}`,
          );
          setActivities(response.activities);
        } else if (page === "history") {
          const response = await apiGet<{ history: HistoryItem[] }>("/api/history");
          setHistory(response.history);
        } else if (page === "settings") {
          setDatabaseStatus(await apiGet<DatabaseHealth>("/api/database/status"));
        }
      } catch (error) {
        if (active) setPageError(messageFrom(error));
      } finally {
        if (active) setPageLoading(false);
      }
    };

    void loadPageData();
    return () => {
      active = false;
    };
  }, [page, sessionId]);

  useEffect(() => {
    if (schema && !schema.tables.some((table) => table.name === selectedTable)) {
      setSelectedTable(schema.tables[0]?.name ?? "");
    }
  }, [schema, selectedTable]);

  const currentTable = schema?.tables.find((table) => table.name === selectedTable);
  const numericColumns =
    currentTable
      ? currentTable.columns
          .filter((column) => currentTable.preview.some((row) => typeof row[column.name] === "number"))
          .map((column) => column.name)
      : [];

  useEffect(() => {
    if (numericColumns.length > 0 && !numericColumns.includes(selectedColumn)) {
      setSelectedColumn(
        numericColumns.find((column) => !/(^id$|_id$)/i.test(column)) ?? numericColumns[0] ?? "",
      );
    }
  }, [numericColumns, selectedColumn]);

  async function submitQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const prompt = question.trim();
    if (!prompt || submitting) return;

    setMessages((current) => [...current, {
      id: window.crypto.randomUUID(),
      role: "user",
      text: prompt,
    }]);
    setQuestion("");
    setQueryError("");
    setSubmitting(true);

    try {
      const result = await apiPost<QueryResponse>("/api/agent/query", {
        question: prompt,
        session_id: sessionId,
      });
      setMessages((current) => [...current, {
        id: window.crypto.randomUUID(),
        role: "assistant",
        text: result.answer,
        result,
      }]);
      setActivities(result.activities);
      void apiGet<DashboardOverview>("/api/dashboard/overview")
        .then(setOverview)
        .catch((error: unknown) => setOverviewError(messageFrom(error)));
    } catch (error) {
      setQueryError(messageFrom(error));
    } finally {
      setSubmitting(false);
    }
  }

  const tableRows = (tables: TableSummaryLike[]) =>
    tables.map((table) => ({ name: table.name, row_count: table.row_count }));

  let pageContent;
  if (page === "overview") {
    pageContent = (
      <OverviewPage
        overview={overview}
        loading={overviewLoading}
        error={overviewError}
        onNavigate={setPage}
      />
    );
  } else if (page === "workspace") {
    pageContent = (
      <WorkspacePage
        messages={messages}
        question={question}
        submitting={submitting}
        error={queryError}
        onQuestionChange={setQuestion}
        onSubmit={submitQuestion}
      />
    );
  } else if (page === "analytics") {
    pageContent = pageLoading ? (
      <LoadingState />
    ) : pageError ? (
      <ErrorBanner message={pageError} />
    ) : (
      <AnalyticsPage
        tables={schema?.tables ?? []}
        selectedTable={selectedTable}
        selectedColumn={selectedColumn}
        numericColumns={numericColumns}
        table={currentTable}
        onTableChange={setSelectedTable}
        onColumnChange={setSelectedColumn}
      />
    );
  } else if (page === "database") {
    pageContent = pageLoading ? (
      <LoadingState />
    ) : pageError ? (
      <ErrorBanner message={pageError} />
    ) : (
      <DatabasePage tables={schema?.tables ?? []} />
    );
  } else if (page === "activity") {
    pageContent = pageLoading ? (
      <LoadingState />
    ) : pageError ? (
      <ErrorBanner message={pageError} />
    ) : (
      <ActivityList activities={activities} />
    );
  } else if (page === "history") {
    pageContent = pageLoading ? (
      <LoadingState />
    ) : pageError ? (
      <ErrorBanner message={pageError} />
    ) : (
      <HistoryPage history={history} />
    );
  } else {
    pageContent = pageLoading ? (
      <LoadingState />
    ) : pageError ? (
      <ErrorBanner message={pageError} />
    ) : (
      <SettingsPage
        database={databaseStatus}
        llmConfigured={overview?.llm_configured ?? false}
        temporaryFixture={overview?.temporary_fixture ?? false}
      />
    );
  }

  const activePage = pageCopy[page];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); setPage("overview"); }}>
          <span className="brand-mark">Y</span>
          <span>
            <strong>Yantrix</strong>
            <small>University Intelligence</small>
          </span>
        </a>

        <div className="nav-label">WORKSPACE</div>
        <nav className="primary-nav" aria-label="Main navigation">
          {navigation.map((item) => (
            <button
              aria-current={page === item.id ? "page" : undefined}
              className={`nav-item ${page === item.id ? "active" : ""}`}
              key={item.id}
              onClick={() => setPage(item.id)}
              type="button"
            >
              <span className="nav-icon">{item.icon}</span>
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="nav-label">SYSTEM STATUS</div>
          <div className={`connection-card ${health?.connected ? "connected" : "disconnected"}`}>
            <span className="connection-dot" />
            <span>{health?.connected ? "Database connected" : "Database unavailable"}</span>
          </div>
          <p className="sidebar-note">Your database tools, AI workspace, and activity are all here.</p>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Workspace</span>
            <span className="crumb-divider">/</span>
            <strong>{activePage.title}</strong>
          </div>
          <div className={`api-status ${health?.connected ? "online" : ""}`}>
            <span className="status-pulse" />
            {health?.connected ? "API online" : "Checking connection"}
          </div>
        </header>

        <main className="page-content">
          <div className="page-heading">
            <div>
              <p className="eyebrow">UNIVERSITY INTELLIGENCE</p>
              <h1>{activePage.title}</h1>
              <p className="page-description">{activePage.description}</p>
            </div>
            {page === "overview" && (
              <button className="button button-primary heading-action" onClick={() => setPage("workspace")} type="button">
                <span aria-hidden="true">+</span> Ask a question
              </button>
            )}
          </div>
          {pageContent}
          <footer className="app-footer">
            <span>Yantrix Intelligence</span>
            <span>Read-only database access</span>
          </footer>
        </main>
      </div>
    </div>
  );

  function OverviewPage({
    overview: data,
    loading,
    error,
    onNavigate,
  }: {
    overview: DashboardOverview | null;
    loading: boolean;
    error: string;
    onNavigate: (target: PageId) => void;
  }) {
    if (loading) return <LoadingState label="Loading your dashboard…" />;
    if (error) return <ErrorBanner message={error} />;
    if (!data) return <EmptyState message="Dashboard data is not available." />;

    return (
      <>
        <section className="metric-grid" aria-label="Database summary">
          <MetricCard label="Tables" value={formatNumber(data.table_count)} accent="blue" />
          <MetricCard label="Total records" value={formatNumber(data.record_count)} accent="violet" />
          <MetricCard
            label="Database"
            value={data.temporary_fixture ? "Sample data" : "Connected"}
            accent="teal"
          />
          <MetricCard
            label="AI model"
            value={data.llm_configured ? "Configured" : "Not configured"}
            accent="amber"
          />
        </section>

        <section className="section-block">
          <div className="section-title">
            <div>
              <h2>Quick access</h2>
              <p>Jump straight into the tools you use most.</p>
            </div>
          </div>
          <div className="quick-grid">
            <QuickCard
              label="Ask the database"
              description="Use plain language to find answers."
              icon="AI"
              onClick={() => onNavigate("workspace")}
            />
            <QuickCard
              label="Explore tables"
              description="Inspect columns and relationships."
              icon="DB"
              onClick={() => onNavigate("database")}
            />
            <QuickCard
              label="View analytics"
              description="Chart numeric data from a table."
              icon="AN"
              onClick={() => onNavigate("analytics")}
            />
          </div>
        </section>

        <section className="section-block">
          <div className="section-title">
            <div>
              <h2>Available tables</h2>
              <p>Tables currently available to explore.</p>
            </div>
            <button className="text-button" onClick={() => onNavigate("database")} type="button">
              Open explorer <span aria-hidden="true">→</span>
            </button>
          </div>
          <DataTable rows={tableRows(data.tables)} label="Available database tables" />
        </section>

        <section className="section-block">
          <div className="section-title">
            <div>
              <h2>Recent activity</h2>
              <p>Your latest database questions.</p>
            </div>
            <button className="text-button" onClick={() => onNavigate("history")} type="button">
              View history <span aria-hidden="true">→</span>
            </button>
          </div>
          {data.recent_query_activity.length ? (
            <div className="activity-cards">
              {data.recent_query_activity.slice(0, 5).map((item, index) => (
                <div className="recent-item" key={`${item.timestamp}-${index}`}>
                  <span className="recent-icon">Q</span>
                  <span className="recent-question">{item.question}</span>
                  <time>{formatDate(item.timestamp)}</time>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message="No questions yet. Start with the AI workspace." />
          )}
        </section>
      </>
    );
  }

  function WorkspacePage({
    messages: chatMessages,
    question: currentQuestion,
    submitting: isSubmitting,
    error,
    onQuestionChange,
    onSubmit,
  }: {
    messages: ChatMessage[];
    question: string;
    submitting: boolean;
    error: string;
    onQuestionChange: (value: string) => void;
    onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  }) {
    const suggestions = [
      "How many students are in the database?",
      "Show me the available tables",
      "What is the average attendance?",
    ];

    return (
      <div className="workspace-layout">
        <section className="chat-panel">
          <div className="chat-toolbar">
            <div className="assistant-avatar">Y</div>
            <div>
              <strong>Database assistant</strong>
              <span>Answers are grounded in your database</span>
            </div>
            <span className="read-only-badge">READ ONLY</span>
          </div>

          <div className="chat-messages" aria-live="polite">
            {chatMessages.length === 0 ? (
              <div className="chat-welcome">
                <div className="welcome-mark">Y</div>
                <h2>What would you like to know?</h2>
                <p>Ask a question about the university data. You can inspect the SQL behind every answer.</p>
                <div className="suggestion-list">
                  {suggestions.map((suggestion) => (
                    <button
                      className="suggestion-chip"
                      key={suggestion}
                      onClick={() => onQuestionChange(suggestion)}
                      type="button"
                    >
                      {suggestion} <span aria-hidden="true">↗</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              chatMessages.map((message) => (
                <article className={`chat-message ${message.role}`} key={message.id}>
                  <div className="message-avatar">{message.role === "assistant" ? "Y" : "YOU"}</div>
                  <div className="message-body">
                    <span className="message-author">{message.role === "assistant" ? "Yantrix" : "You"}</span>
                    <p className="message-text">{message.text}</p>
                    {message.result && <QueryDetails result={message.result} onAsk={onQuestionChange} />}
                  </div>
                </article>
              ))
            )}
            {isSubmitting && (
              <div className="assistant-thinking" role="status">
                <span className="spinner" /> Investigating your question…
              </div>
            )}
          </div>

          {error && <ErrorBanner message={error} />}

          <form className="chat-composer" onSubmit={onSubmit}>
            <label className="sr-only" htmlFor="question-input">Ask about your database</label>
            <textarea
              id="question-input"
              maxLength={2000}
              onChange={(event) => onQuestionChange(event.target.value)}
              placeholder="Ask a question about your data…"
              rows={2}
              value={currentQuestion}
            />
            <div className="composer-footer">
              <span>Read-only SQL · Your data is not modified</span>
              <button
                className="button button-primary"
                disabled={isSubmitting || !currentQuestion.trim()}
                type="submit"
              >
                {isSubmitting ? "Working…" : "Send question"}
                <span aria-hidden="true">↗</span>
              </button>
            </div>
          </form>
        </section>

        <aside className="workspace-aside">
          <div className="aside-card">
            <div className="aside-icon">✦</div>
            <h3>How it works</h3>
            <ol className="how-list">
              <li><span>1</span> Your question is matched to the database schema.</li>
              <li><span>2</span> A read-only query is generated and validated.</li>
              <li><span>3</span> Results are summarized here for you.</li>
            </ol>
          </div>
          <div className="aside-card safety-card">
            <span className="safety-mark">✓</span>
            <div>
              <strong>Safe by design</strong>
              <p>Queries are restricted to read-only SELECT statements.</p>
            </div>
          </div>
        </aside>
      </div>
    );
  }

  function AnalyticsPage({
    tables,
    selectedTable: currentSelection,
    selectedColumn: columnSelection,
    numericColumns: numberColumns,
    table,
    onTableChange,
    onColumnChange,
  }: {
    tables: DatabaseTable[];
    selectedTable: string;
    selectedColumn: string;
    numericColumns: string[];
    table?: DatabaseTable;
    onTableChange: (value: string) => void;
    onColumnChange: (value: string) => void;
  }) {
    if (tables.length === 0) return <EmptyState message="No database tables were found." />;
    const categoryColumn =
      table?.columns.find((column) =>
        table.preview.some((row) => typeof row[column.name] === "string"),
      )?.name ??
      table?.columns.find((column) => column.name !== columnSelection)?.name ??
      columnSelection;

    return (
      <>
        <section className="filter-panel">
          <div className="field-group">
            <label htmlFor="analytics-table">Table</label>
            <select id="analytics-table" onChange={(event) => onTableChange(event.target.value)} value={currentSelection}>
              {tables.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
            </select>
          </div>
          <div className="field-group">
            <label htmlFor="analytics-column">Numeric column</label>
            <select
              disabled={numberColumns.length === 0}
              id="analytics-column"
              onChange={(event) => onColumnChange(event.target.value)}
              value={columnSelection}
            >
              {numberColumns.length === 0 ? (
                <option value="">No numeric preview fields</option>
              ) : (
                numberColumns.map((column) => <option key={column} value={column}>{column}</option>)
              )}
            </select>
          </div>
          <span className="sample-note">Charts use the first 10 preview rows.</span>
        </section>
        {table && numberColumns.length > 0 && columnSelection && (
          <BarChart rows={table.preview} x={categoryColumn} y={columnSelection} />
        )}
        <section className="section-block">
          <div className="section-title">
            <div>
              <h2>{table?.name ?? "Table preview"}</h2>
              <p>{table ? `${formatNumber(table.row_count)} total rows · showing a sample` : "Select a table to begin."}</p>
            </div>
          </div>
          {table && <DataTable rows={table.preview} label={`${table.name} sample rows`} />}
        </section>
      </>
    );
  }

  function DatabasePage({ tables }: { tables: DatabaseTable[] }) {
    if (tables.length === 0) return <EmptyState message="No database tables were found." />;
    return (
      <div className="database-list">
        {tables.map((table) => (
          <details className="table-card" key={table.name}>
            <summary>
              <span className="table-symbol">T</span>
              <span className="table-card-name">{table.name}</span>
              <span className="table-row-count">{formatNumber(table.row_count)} rows</span>
              <span className="details-chevron">⌄</span>
            </summary>
            <div className="table-card-content">
              <div className="section-title compact">
                <div><h3>Columns</h3><p>Fields and database types.</p></div>
              </div>
              <div className="column-grid">
                {table.columns.map((column) => (
                  <div className="column-item" key={column.name}>
                    <span className="column-mark">{column.primary_key ? "PK" : "•"}</span>
                    <span className="column-name">{column.name}</span>
                    <span className="column-type">{column.type || "TEXT"}</span>
                  </div>
                ))}
              </div>
              {table.foreign_keys.length > 0 && (
                <>
                  <div className="section-title compact">
                    <div><h3>Relationships</h3><p>Foreign key references.</p></div>
                  </div>
                  <DataTable
                    rows={table.foreign_keys}
                    label={`${table.name} relationships`}
                    emptyMessage="No relationships."
                  />
                </>
              )}
              <div className="section-title compact">
                <div><h3>Sample rows</h3><p>First 10 records.</p></div>
              </div>
              <DataTable rows={table.preview} label={`${table.name} sample rows`} />
            </div>
          </details>
        ))}
      </div>
    );
  }

  function HistoryPage({ history: items }: { history: HistoryItem[] }) {
    if (items.length === 0) return <EmptyState message="No query history yet." />;
    const rows = items.map((item) => ({
      question: item.question,
      timestamp: formatDate(item.timestamp),
      session: item.session_id,
    }));
    return <DataTable rows={rows} label="Query history" />;
  }

  function SettingsPage({
    database,
    llmConfigured,
    temporaryFixture,
  }: {
    database: DatabaseHealth | null;
    llmConfigured: boolean;
    temporaryFixture: boolean;
  }) {
    return (
      <div className="settings-grid">
        <section className="settings-card">
          <div className="settings-card-heading">
            <span className="settings-icon">DB</span>
            <div><h2>Database</h2><p>Connection and access mode.</p></div>
          </div>
          <div className="settings-row">
            <span>Connection</span>
            <span className={`state-pill ${database?.connected ? "good" : "bad"}`}>
              {database?.connected ? "Connected" : "Unavailable"}
            </span>
          </div>
          <div className="settings-row">
            <span>Access</span><strong>{database?.read_only ? "Read-only" : "Unknown"}</strong>
          </div>
          <div className="settings-row">
            <span>Dataset</span><strong>{temporaryFixture ? "Development fixture" : "Configured database"}</strong>
          </div>
          <div className="settings-path">
            <span>Active database path</span>
            <code>{database?.path ?? "Loading…"}</code>
          </div>
        </section>
        <section className="settings-card">
          <div className="settings-card-heading">
            <span className="settings-icon ai">AI</span>
            <div><h2>Language model</h2><p>Provider credentials stay on the server.</p></div>
          </div>
          <div className="settings-row">
            <span>Configuration</span>
            <span className={`state-pill ${llmConfigured ? "good" : "warning"}`}>
              {llmConfigured ? "Configured" : "Needs setup"}
            </span>
          </div>
          <div className="settings-note">
            {llmConfigured
              ? "The selected provider has a key configured."
              : "Set a provider API key in the server environment to enable model-powered queries."}
          </div>
        </section>
      </div>
    );
  }
}

interface TableSummaryLike {
  name: string;
  row_count: number;
}

function MetricCard({
  label,
  value,
  accent,
}: {
  label: string;
  value: string;
  accent: "blue" | "violet" | "teal" | "amber";
}) {
  return (
    <article className={`metric-card ${accent}`}>
      <div className="metric-card-top"><span className="metric-accent" /><span>{label}</span></div>
      <strong>{value}</strong>
    </article>
  );
}

function QuickCard({
  label,
  description,
  icon,
  onClick,
}: {
  label: string;
  description: string;
  icon: string;
  onClick: () => void;
}) {
  return (
    <button className="quick-card" onClick={onClick} type="button">
      <span className="quick-icon">{icon}</span>
      <span className="quick-card-copy">
        <strong>{label}</strong>
        <span>{description}</span>
      </span>
      <span className="quick-arrow" aria-hidden="true">↗</span>
    </button>
  );
}

function QueryDetails({
  result,
  onAsk,
}: {
  result: QueryResponse;
  onAsk: (value: string) => void;
}) {
  const records = result.execution?.records ?? [];
  const chart = result.analysis?.chart;

  return (
    <div className="query-result">
      {result.error && <ErrorBanner message={result.error} />}
      {records.length > 0 && <DataTable rows={records} label="Query result records" />}
      {chart && records.length > 0 && <BarChart rows={records} x={chart.x} y={chart.y} />}
      <details className="sql-details">
        <summary>SQL and execution details</summary>
        <pre><code>{result.sql || "No SQL generated."}</code></pre>
        <div className="execution-meta">
          <span>{result.execution?.validation || "Validated read-only query"}</span>
          <span>{formatNumber(result.execution?.duration_ms ?? 0)} ms</span>
        </div>
      </details>
      {result.follow_up_questions.length > 0 && (
        <div className="follow-up-list">
          {result.follow_up_questions.map((followUp) => (
            <button className="follow-up-button" key={followUp} onClick={() => onAsk(followUp)} type="button">
              {followUp} <span aria-hidden="true">↗</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default App;
