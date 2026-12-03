import { jsPDF } from "jspdf";
import type { ChartSpec, QueryResponse, QueryStep, Row } from "./api";

const colors: Array<[number, number, number]> = [
  [45, 99, 212],
  [20, 148, 135],
  [125, 87, 190],
  [224, 139, 43],
  [205, 79, 91],
  [67, 133, 186],
];

export function downloadInvestigationReport(result: QueryResponse): void {
  const document = new jsPDF();
  const pageWidth = document.internal.pageSize.getWidth();
  const pageHeight = document.internal.pageSize.getHeight();
  let y = 18;

  const ensureSpace = (height: number) => {
    if (y + height > pageHeight - 16) {
      document.addPage();
      y = 18;
    }
  };
  const section = (title: string, text: string) => {
    const lines = document.splitTextToSize(text, pageWidth - 30) as string[];
    ensureSpace(lines.length * 5 + 13);
    document.setFont("helvetica", "bold");
    document.setFontSize(12);
    document.text(title, 15, y);
    y += 6;
    document.setFont("helvetica", "normal");
    document.setFontSize(9);
    document.text(lines, 15, y);
    y += lines.length * 4.5 + 7;
  };

  document.setFont("helvetica", "bold");
  document.setFontSize(19);
  document.text("University Intelligence Report", 15, y);
  y += 10;
  document.setFont("helvetica", "normal");
  document.setFontSize(8);
  document.setTextColor(95, 107, 125);
  document.text(`Generated ${new Date().toLocaleString()}`, 15, y);
  y += 8;
  document.setTextColor(23, 32, 51);

  section("Original question", result.question);
  section("Findings", result.answer);

  const summary = Object.entries(result.analysis?.summary ?? {})
    .map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`)
    .join(" | ");
  if (summary) section("Statistics", summary);

  for (const step of reportSteps(result)) {
    const records = step.execution.records ?? [];
    section(`Investigation: ${step.title}`, `${step.question}\nStatus: ${step.status}`);
    const stepStatistics = Object.entries(step.analysis?.summary ?? {})
      .map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`)
      .join(" | ");
    if (stepStatistics) section("Step statistics", stepStatistics);
    const chart = step.analysis?.chart;
    if (chart && records.length > 0) drawChart(document, chart, records, ensureSpace, () => y, (value) => { y = value; });
    if (records.length > 0) drawEvidenceTable(document, records, ensureSpace, () => y, (value) => { y = value; });
    if (step.sql) section("SQL used", step.sql);
  }

  const recommendations = result.analysis?.recommendations ?? [];
  if (recommendations.length) section("Recommendations", recommendations.join("\n"));
  if (result.warnings.length) section("Notices", result.warnings.join("\n"));

  document.save(`university-investigation-${safeFilename(result.question)}.pdf`);
}

function reportSteps(result: QueryResponse): QueryStep[] {
  if (result.queries.length) return result.queries;
  return [{
    id: "result",
    title: "Query result",
    question: result.question,
    sql: result.sql,
    status: result.execution.status,
    execution: result.execution,
    analysis: { chart: result.analysis.chart },
  }];
}

function drawChart(
  document: jsPDF,
  chart: ChartSpec,
  rows: Row[],
  ensureSpace: (height: number) => void,
  currentY: () => number,
  setY: (value: number) => void,
): void {
  ensureSpace(75);
  const y = currentY();
  document.setFont("helvetica", "bold");
  document.setFontSize(11);
  document.text(chart.title ?? `Generated ${chart.type} visualization`, 15, y);
  let nextY = y + 8;

  if (chart.type === "kpi") {
    for (const [index, metric] of (chart.metrics ?? []).entries()) {
      const [red, green, blue] = colors[index % colors.length];
      document.setFillColor(red, green, blue);
      document.roundedRect(15 + (index % 3) * 58, nextY + Math.floor(index / 3) * 22, 52, 18, 2, 2, "F");
      document.setTextColor(255, 255, 255);
      document.setFontSize(8);
      document.text(metric.label.slice(0, 25), 18 + (index % 3) * 58, nextY + 7 + Math.floor(index / 3) * 22);
      document.setFont("helvetica", "bold");
      document.setFontSize(10);
      document.text(String(metric.value), 18 + (index % 3) * 58, nextY + 14 + Math.floor(index / 3) * 22);
      document.setFont("helvetica", "normal");
    }
    nextY += Math.ceil((chart.metrics?.length ?? 0) / 3) * 22;
  } else if (chart.type === "bar" || chart.type === "line" || chart.type === "pie") {
    const points = rows
      .map((row, index) => ({
        label: String(row[chart.x ?? ""] ?? `Row ${index + 1}`).slice(0, 14),
        series: chart.series ? String(row[chart.series] ?? "Series") : "",
        value: Number(row[chart.y ?? ""]),
      }))
      .filter((point) => Number.isFinite(point.value))
      .slice(0, 8);
    if (points.length) {
      if (chart.type === "pie") {
        drawPie(document, points, 40, nextY + 24);
        document.setFontSize(7);
        points.forEach((point, index) => {
          document.setFillColor(...colors[index % colors.length]);
          document.rect(78, nextY + index * 6, 3, 3, "F");
          document.text(`${point.label}: ${point.value}`, 84, nextY + index * 6 + 3);
        });
      } else {
        const chartX = 20;
        const chartY = nextY + 45;
        const chartHeight = 38;
        const chartWidth = 165;
        const max = Math.max(...points.map((point) => Math.abs(point.value)), 1);
        document.setDrawColor(195, 204, 218);
        document.line(chartX, chartY, chartX + chartWidth, chartY);
        document.line(chartX, chartY - chartHeight, chartX, chartY);
        if (chart.type === "line") {
          const groups = new Map<string, typeof points>();
          points.forEach((point) => {
            const group = groups.get(point.series) ?? [];
            group.push(point);
            groups.set(point.series, group);
          });
          const largestGroup = Math.max(...Array.from(groups.values(), (group) => group.length));
          Array.from(groups.values()).forEach((group, groupIndex) => {
            const [red, green, blue] = colors[groupIndex % colors.length];
            group.forEach((point, index) => {
              const x = chartX + 5 + index * (chartWidth - 10) / Math.max(largestGroup - 1, 1);
              const valueY = chartY - (Math.abs(point.value) / max) * chartHeight;
              if (index > 0) {
                const previous = group[index - 1];
                const previousX = chartX + 5 + (index - 1) * (chartWidth - 10) / Math.max(largestGroup - 1, 1);
                const previousY = chartY - (Math.abs(previous.value) / max) * chartHeight;
                document.setDrawColor(red, green, blue);
                document.setLineWidth(0.8);
                document.line(previousX, previousY, x, valueY);
              }
              document.setFillColor(red, green, blue);
              document.circle(x, valueY, 1.2, "F");
              if (groupIndex === 0) {
                document.setFontSize(6);
                document.text(point.label, x, chartY + 5, { align: "center" });
              }
            });
          });
        } else {
          points.forEach((point, index) => {
            const x = chartX + 5 + index * (chartWidth - 10) / Math.max(points.length - 1, 1);
            const valueY = chartY - (Math.abs(point.value) / max) * chartHeight;
            document.setFillColor(...colors[index % colors.length]);
            document.rect(x - 4, valueY, 8, chartY - valueY, "F");
            document.setFontSize(6);
            document.text(point.label, x, chartY + 5, { align: "center" });
          });
        }
      }
      nextY += chart.type === "pie" ? 57 : 58;
    }
  }
  document.setTextColor(23, 32, 51);
  setY(nextY + 6);
}

function drawPie(
  document: jsPDF,
  points: Array<{ label: string; value: number }>,
  centerX: number,
  centerY: number,
): void {
  const total = points.reduce((sum, point) => sum + Math.max(point.value, 0), 0);
  if (total <= 0) return;
  let angle = -Math.PI / 2;
  points.forEach((point, index) => {
    const span = Math.max(point.value, 0) / total * Math.PI * 2;
    const [red, green, blue] = colors[index % colors.length];
    document.setFillColor(red, green, blue);
    const segments = Math.max(2, Math.ceil(span / (Math.PI / 18)));
    for (let segment = 0; segment < segments; segment += 1) {
      const start = angle + span * segment / segments;
      const end = angle + span * (segment + 1) / segments;
      document.triangle(
        centerX,
        centerY,
        centerX + Math.cos(start) * 20,
        centerY + Math.sin(start) * 20,
        centerX + Math.cos(end) * 20,
        centerY + Math.sin(end) * 20,
        "F",
      );
    }
    angle += span;
  });
}

function drawEvidenceTable(
  document: jsPDF,
  rows: Row[],
  ensureSpace: (height: number) => void,
  currentY: () => number,
  setY: (value: number) => void,
): void {
  const columns = Object.keys(rows[0] ?? {}).slice(0, 6);
  const visibleRows = rows.slice(0, 12);
  ensureSpace((visibleRows.length + 2) * 6 + 10);
  let y = currentY();
  document.setFont("helvetica", "bold");
  document.setFontSize(8);
  document.text(`Supporting records (${visibleRows.length} of ${rows.length})`, 15, y);
  y += 5;

  const columnWidth = 180 / Math.max(columns.length, 1);
  document.setFillColor(237, 243, 255);
  document.rect(15, y - 3, 180, 6, "F");
  columns.forEach((column, index) => {
    document.text(column.replaceAll("_", " ").slice(0, 20), 16 + index * columnWidth, y + 1);
  });
  y += 7;
  document.setFont("helvetica", "normal");
  document.setFontSize(7);
  visibleRows.forEach((row) => {
    ensureSpace(7);
    y = currentY();
    columns.forEach((column, index) => {
      document.text(String(row[column] ?? "—").slice(0, 24), 16 + index * columnWidth, y);
    });
    setY(y + 5);
  });
  setY(currentY() + 4);
}

function safeFilename(question: string): string {
  return question.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 48) || "report";
}
