import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  apiGet,
  apiPostStream,
  type AgentActivity,
  type AnomalyReport,
  type ChartSpec,
  type DashboardOverview,
  type DatabaseHealth,
  type DatabaseRelationship,
  type DatabaseSchema,
  type DatabaseTable,
  type HistoryItem,
  type QueryStep,
  type QueryResponse,
  type Row,
} from "./api";

type PageId =
  | "overview"
  | "workspace"
  | "analytics"
  | "database"
  | "insights"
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
  { id: "insights", label: "Insights & anomalies", icon: "IN" },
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
  insights: {
    title: "Insights & anomalies",
    description: "Review unusual values calculated from actual database records.",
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

function Visualization({ rows, chart }: { rows: Row[]; chart: ChartSpec }) {
  if (chart.type === "kpi") {
    return (
      <div className="insight-kpi-grid">
        {(chart.metrics ?? []).map((metric) => (
          <article className="insight-kpi" key={metric.label}>
            <span>{metric.label.replaceAll("_", " ")}</span>
            <strong>{formatNumber(metric.value)}</strong>
          </article>
        ))}
      </div>
    );
  }
  if (chart.type === "table") {
    return <DataTable rows={rows} label="Comparison results" />;
  }
  const x = chart.x;
  const y = chart.y;
  if (!x || !y) return null;
  if (chart.type === "bar") return <BarChart rows={rows} x={x} y={y} />;

  const points = rows
    .map((row, index) => ({
      label: displayValue(row[x] ?? `Row ${index + 1}`),
      series: chart.series ? displayValue(row[chart.series] ?? "Series") : "",
      value: Number(row[y]),
    }))
    .filter((point) => Number.isFinite(point.value))
    .slice(0, 10);
  if (points.length === 0) return null;

  if (chart.type === "line") {
    const maximum = Math.max(...points.map((point) => Math.abs(point.value)), 1);
    const groups = new Map<string, typeof points>();
    points.forEach((point) => {
      const group = groups.get(point.series) ?? [];
      group.push(point);
      groups.set(point.series, group);
    });
    const largestGroup = Math.max(...Array.from(groups.values(), (group) => group.length));
    return (
      <div className="chart-card">
        <div className="section-title compact">
          <div><h3>{y.replaceAll("_", " ")}</h3><p>Trend by {x.replaceAll("_", " ")}</p></div>
        </div>
        <svg className="line-chart" viewBox="0 0 600 190" role="img" aria-label={`${y} trend by ${x}`}>
          <line x1="20" y1="150" x2="580" y2="150" />
          {Array.from(groups.entries()).map(([series, group], groupIndex) => {
            const coordinates = group.map((point, index) => ({
              ...point,
              x: 24 + index * (552 / Math.max(largestGroup - 1, 1)),
              y: 145 - (Math.abs(point.value) / maximum) * 112,
            }));
            const color = `var(--chart-${groupIndex % 6})`;
            return (
              <g key={series || "trend"}>
                <polyline points={coordinates.map((point) => `${point.x},${point.y}`).join(" ")} style={{ stroke: color }} />
                {coordinates.map((point) => (
                  <g key={`${point.label}-${point.x}`}>
                    <circle cx={point.x} cy={point.y} r="4" style={{ stroke: color }} />
                    {groupIndex === 0 && (
                      <text x={point.x} y="172" textAnchor="middle">{point.label.slice(0, 12)}</text>
                    )}
                  </g>
                ))}
              </g>
            );
          })}
        </svg>
        {chart.series && (
          <div className="line-legend">
            {Array.from(groups.keys()).map((series, index) => (
              <span key={series}>
                <i style={{ background: `var(--chart-${index % 6})` }} />
                {series}
              </span>
            ))}
          </div>
        )}
      </div>
    );
  }

  const total = points.reduce((sum, point) => sum + Math.max(point.value, 0), 0);
  let offset = 0;
  const slices = points.map((point, index) => {
    const amount = total ? Math.max(point.value, 0) / total * 100 : 0;
    const start = offset;
    offset += amount;
    return { ...point, amount, start, color: `var(--chart-${index % 6})` };
  });
  const gradient = slices
    .map((slice) => `${slice.color} ${slice.start}% ${slice.start + slice.amount}%`)
    .join(", ");
  return (
    <div className="chart-card pie-layout">
      <div className="section-title compact">
        <div><h3>{y.replaceAll("_", " ")}</h3><p>Share by {x.replaceAll("_", " ")}</p></div>
      </div>
      <div className="pie-chart-wrap">
        <div className="pie-chart" style={{ background: `conic-gradient(${gradient})` }} role="img" aria-label={`${y} distribution by ${x}`} />
        <ul className="pie-legend">
          {slices.map((slice) => (
            <li key={slice.label}>
              <span style={{ background: slice.color }} />
              <strong>{slice.label}</strong>
              <small>{slice.amount.toFixed(1)}%</small>
            </li>
          ))}
        </ul>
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
  const [liveActivities, setLiveActivities] = useState<AgentActivity[]>([]);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [anomalyReport, setAnomalyReport] = useState<AnomalyReport | null>(null);
  const [databaseStatus, setDatabaseStatus] = useState<DatabaseHealth | null>(null);
  const [selectedTable, setSelectedTable] = useState("");
  const [selectedSchemaTable, setSelectedSchemaTable] = useState("");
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
        } else if (page === "insights") {
          setAnomalyReport(await apiGet<AnomalyReport>("/api/analytics/anomalies"));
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

  useEffect(() => {
    if (schema && !schema.tables.some((table) => table.name === selectedSchemaTable)) {
      setSelectedSchemaTable(schema.tables[0]?.name ?? "");
    }
  }, [schema, selectedSchemaTable]);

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
    setLiveActivities([]);
    setSubmitting(true);

    try {
      const result = await apiPostStream(
        "/api/agent/query/stream",
        { question: prompt, session_id: sessionId },
        (activity) => {
          setActivities((current) => [...current, activity]);
          setLiveActivities((current) => [...current, activity]);
        },
      );
      setMessages((current) => [...current, {
        id: window.crypto.randomUUID(),
        role: "assistant",
        text: result.answer,
        result,
      }]);
      setActivities(result.activities);
      setLiveActivities(result.activities);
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
        activities={liveActivities}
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
      <DatabasePage
        tables={schema?.tables ?? []}
        relationships={schema?.relationships ?? []}
        selectedTable={selectedSchemaTable}
        onSelectTable={setSelectedSchemaTable}
      />
    );
  } else if (page === "insights") {
    pageContent = pageLoading ? (
      <LoadingState />
    ) : pageError ? (
      <ErrorBanner message={pageError} />
    ) : (
      <InsightsPage report={anomalyReport} />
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
            <QuickCard
              label="Review data insights"
              description="Find unusual values in database records."
              icon="IN"
              onClick={() => onNavigate("insights")}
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
    activities: currentActivities,
    question: currentQuestion,
    submitting: isSubmitting,
    error,
    onQuestionChange,
    onSubmit,
  }: {
    messages: ChatMessage[];
    activities: AgentActivity[];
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
            <div className="section-title compact">
              <div><h3>Live agent activity</h3><p>Steps update as the investigation runs.</p></div>
              {isSubmitting && <span className="live-indicator">LIVE</span>}
            </div>
            <ActivityList activities={currentActivities} />
          </div>
          <div className="aside-card safety-card">
            <span className="safety-mark">✓</span>
            <div>
              <strong>Evidence first</strong>
              <p>Each query is validated as read-only, and unsupported data is called out.</p>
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

  function DatabasePage({
    tables,
    relationships,
    selectedTable: activeTable,
    onSelectTable,
  }: {
    tables: DatabaseTable[];
    relationships: DatabaseRelationship[];
    selectedTable: string;
    onSelectTable: (table: string) => void;
  }) {
    if (tables.length === 0) return <EmptyState message="No database tables were found." />;
    return (
      <>
        <section className="section-block schema-explorer">
          <div className="section-title">
            <div>
              <h2>Relationship explorer</h2>
              <p>Choose a table to inspect verified joins and inferred candidates.</p>
            </div>
          </div>
          <div className="relationship-workspace">
            <div className="relationship-table-list" aria-label="Database tables">
              {tables.map((table) => (
                <button
                  aria-pressed={activeTable === table.name}
                  className={`relationship-table-node ${activeTable === table.name ? "selected" : ""}`}
                  key={table.name}
                  onClick={() => onSelectTable(table.name)}
                  type="button"
                >
                  <strong>{table.name}</strong>
                  <span>{formatNumber(table.row_count)} rows · {table.columns.length} columns</span>
                </button>
              ))}
            </div>
            <div className="relationship-detail">
              <h3>{activeTable || "Select a table"}</h3>
              {relationships.filter((relationship) =>
                relationship.source_table === activeTable || relationship.target_table === activeTable,
              ).length ? (
                <ul>
                  {relationships
                    .filter((relationship) =>
                      relationship.source_table === activeTable || relationship.target_table === activeTable,
                    )
                    .map((relationship) => {
                      const connectedTable = relationship.source_table === activeTable
                        ? relationship.target_table
                        : relationship.source_table;
                      return (
                        <li key={`${relationship.source_table}.${relationship.source_column}-${relationship.target_table}`}>
                          <button
                            className="relationship-link"
                            onClick={() => onSelectTable(connectedTable)}
                            type="button"
                          >
                            <span>
                              {relationship.source_table}.{relationship.source_column}
                              <span aria-hidden="true"> ↔ </span>
                              {relationship.target_table}.{relationship.target_column}
                            </span>
                            <small className={relationship.kind}>
                              {relationship.kind === "declared"
                                ? "Verified foreign key"
                                : `Inferred candidate · ${relationship.confidence}`}
                            </small>
                          </button>
                          <p>{relationship.reason}</p>
                        </li>
                      );
                    })}
                </ul>
              ) : (
                <EmptyState message="No declared or unambiguous candidate relationships for this table." />
              )}
            </div>
          </div>
        </section>
        <div className="database-list">
        {tables.map((table) => (
          <details className="table-card" key={table.name} open={activeTable === table.name}>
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
      </>
    );
  }

  function InsightsPage({ report }: { report: AnomalyReport | null }) {
    if (!report) return <EmptyState message="Anomaly analysis is not available." />;
    return (
      <>
        <section className="metric-grid" aria-label="Anomaly scan coverage">
          <MetricCard label="Numeric fields scanned" value={formatNumber(report.columns_scanned)} accent="blue" />
          <MetricCard label="Rows per field" value={`Up to ${formatNumber(report.row_limit)}`} accent="violet" />
          <MetricCard label="Signals found" value={formatNumber(report.anomalies.length)} accent="amber" />
          <MetricCard label="Detection method" value="IQR" accent="teal" />
        </section>
        <section className="section-block">
          <div className="section-title">
            <div>
              <h2>Observed anomaly signals</h2>
              <p>{report.method}. These are statistical flags, not proof of data errors or causes.</p>
            </div>
          </div>
          <div className="coverage-note">{report.coverage_note}</div>
          {report.anomalies.length === 0 ? (
            <EmptyState message="No outliers were detected in the scanned numeric fields." />
          ) : (
            <div className="anomaly-grid">
              {report.anomalies.map((anomaly) => (
                <article className="anomaly-card" key={`${anomaly.table}.${anomaly.column}`}>
                  <div className="anomaly-heading">
                    <div><h3>{anomaly.table}.{anomaly.column}</h3><span>{anomaly.method}</span></div>
                    <strong>{formatNumber(anomaly.outlier_count)} flagged</strong>
                  </div>
                  <p>
                    Evaluated {formatNumber(anomaly.sampled_rows)} of {formatNumber(anomaly.total_rows)} rows.
                    {" "}{anomaly.coverage_complete ? "Full table coverage." : "Partial coverage; signals may be incomplete."}
                  </p>
                  <p className="anomaly-threshold">
                    Expected range: {anomaly.lower_bound} to {anomaly.upper_bound}
                  </p>
                  <DataTable
                    rows={anomaly.sample_records}
                    label={`${anomaly.table} ${anomaly.column} flagged records`}
                    emptyMessage="No flagged records."
                  />
                </article>
              ))}
            </div>
          )}
        </section>
      </>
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
  const [reportError, setReportError] = useState("");
  const queries: QueryStep[] = result.queries.length
    ? result.queries
    : [{
        id: "result",
        title: "Query result",
        question: result.question,
        sql: result.sql,
        status: result.execution.status,
        execution: result.execution,
        analysis: { chart: result.analysis.chart },
      }];

  return (
    <div className="query-result">
      {result.error && <ErrorBanner message={result.error} />}
      <button
        className="button button-secondary report-button"
        onClick={async () => {
          try {
            const { downloadInvestigationReport } = await import("./report");
            downloadInvestigationReport(result);
            setReportError("");
          } catch (error) {
            setReportError(messageFrom(error));
          }
        }}
        type="button"
      >
        Download PDF report
      </button>
      {reportError && <ErrorBanner message={reportError} />}
      {queries.map((query) => {
        const records = query.execution?.records ?? [];
        return (
          <section className="query-step" key={query.id}>
            <div className="query-step-heading">
              <div><h3>{query.title}</h3><p>{query.question}</p></div>
              <span className={`status-tag ${query.status === "success" ? "success" : "failed"}`}>
                {query.status}
              </span>
            </div>
            {query.execution.error && <ErrorBanner message={query.execution.error} />}
            {records.length > 0 && <DataTable rows={records} label={`${query.title} result records`} />}
            {query.analysis?.chart && records.length > 0 && (
              <Visualization rows={records} chart={query.analysis.chart} />
            )}
            <details className="sql-details">
              <summary>SQL and execution details</summary>
              <pre><code>{query.sql || "No SQL executed."}</code></pre>
              <div className="execution-meta">
                <span>{query.execution?.validation || "Validated read-only query"}</span>
                <span>{formatNumber(query.execution?.duration_ms ?? 0)} ms</span>
              </div>
            </details>
          </section>
        );
      })}
      {(result.analysis?.recommendations ?? []).length > 0 && (
        <section className="recommendation-card">
          <h3>Evidence-based recommendations</h3>
          <ul>
            {result.analysis.recommendations?.map((recommendation) => (
              <li key={recommendation}>{recommendation}</li>
            ))}
          </ul>
        </section>
      )}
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
