import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import * as echarts from "echarts";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, AtlasNode, Attempt } from "./api";
import { useUi } from "./store";
import { useCourseId } from "./shell";

function formatRatio(value: number | null | undefined) {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 100)}%`;
}

function formatMetric(metric: { ratio?: number | null; value?: number | null; definition?: string }) {
  if ("ratio" in metric) return formatRatio(metric.ratio);
  if (metric.value === null || metric.value === undefined) return "—";
  if ((metric.definition || "").toLowerCase().includes("normalised")) return formatRatio(metric.value);
  return String(metric.value);
}

export function AtlasPage() {
  const courseId = useCourseId();
  const setInspector = useUi((state) => state.setInspector);
  const query = useQuery({ queryKey: ["atlas", courseId], queryFn: () => api.atlas(courseId), enabled: Boolean(courseId) });
  const [selected, setSelected] = useState<string>("");
  const nodes = query.data?.nodes ?? [];
  const edges = query.data?.edges ?? [];
  const depth = new Map<string, number>();
  const visiting = new Set<string>();
  function depthOf(id: string): number {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    const parents = edges.filter((edge) => edge.target === id).map((edge) => edge.source);
    const value = parents.length === 0 ? 0 : Math.max(...parents.map(depthOf)) + 1;
    depth.set(id, value);
    visiting.delete(id);
    return value;
  }
  const rowInColumn = new Map<number, number>();
  const flowNodes: Node[] = nodes.map((node) => {
    const column = depthOf(node.id);
    const row = rowInColumn.get(column) ?? 0;
    rowInColumn.set(column, row + 1);
    return {
      id: node.id,
      position: { x: 36 + row * 260, y: column * 148 },
      data: { ...node },
      type: "activity",
      sourcePosition: Position.Bottom,
      targetPosition: Position.Top,
    };
  });
  const flowEdges: Edge[] = edges.map((edge) => ({
    id: `${edge.source}-${edge.target}`,
    source: edge.source,
    target: edge.target,
    style: { stroke: "#2a4fe0", strokeWidth: 2 },
    markerEnd: { type: MarkerType.ArrowClosed, color: "#2a4fe0" },
  }));
  function choose(node: AtlasNode) {
    setSelected(node.id);
    const classLine = node.class_enrolled
      ? ` ${node.class_completed ?? 0} of ${node.class_enrolled} enrolled learners have completed it.`
      : "";
    setInspector(`${node.title} is ${node.state.replaceAll("_", " ")}.${classLine} Prerequisites are the only connections drawn on the map.`);
  }
  return (
    <div>
      <p className="kicker">Learning atlas</p>
      <h1>Where this course actually goes</h1>
      <p className="lede">{query.data?.note}</p>
      <div className="atlas-layout">
        <div className="flow-wrap" aria-hidden="true">
          {query.data && (
            <ReactFlow
              nodes={flowNodes}
              edges={flowEdges}
              nodeTypes={nodeTypes}
              fitView
              nodesDraggable={false}
              nodesConnectable={false}
              nodesFocusable={false}
              edgesFocusable={false}
              disableKeyboardA11y
              proOptions={{ hideAttribution: true }}
              onNodeClick={(_event, node) => choose(node.data as AtlasNode)}
            >
              <Background />
              <Controls showInteractive={false} />
            </ReactFlow>
          )}
        </div>
        <nav className="list-alt" aria-label="Activity list">
          <p className="sr-only" id="atlas-list-help">The map is a visual summary of stored prerequisites. Use this list to move through activities with the keyboard.</p>
          {nodes.map((node) => (
            <button key={node.id} type="button" aria-describedby="atlas-list-help" aria-current={selected === node.id ? "true" : undefined} onClick={() => choose(node)}>
              <strong>{node.title}</strong>
              <div className="fine">{node.module} · {node.type.replaceAll("_", " ")}</div>
              <span className={`state ${node.state}`}>{node.state.replaceAll("_", " ")}</span>
            </button>
          ))}
        </nav>
      </div>
      {selected && (
        <p className="row" style={{ marginTop: "1rem" }}>
          <Link className="solid" to={`/learn/${selected}`} style={{ textDecoration: "none" }}>Open activity</Link>
        </p>
      )}
    </div>
  );
}

function ActivityNode({ data }: NodeProps) {
  const node = data as AtlasNode;
  return (
    <div className={`node-card ${node.state}`}>
      <Handle type="target" position={Position.Top} />
      <div className="fine">{node.module}</div>
      <strong>{node.title}</strong>
      <div><span className={`state ${node.state}`}>{node.state.replaceAll("_", " ")}</span></div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

const nodeTypes = { activity: ActivityNode };

export function LearnHome() {
  const courseId = useCourseId();
  const query = useQuery({ queryKey: ["course", courseId], queryFn: () => api.course(courseId), enabled: Boolean(courseId) });
  const bundle = query.data;
  return (
    <div>
      <p className="kicker">Your learning</p>
      <h1>{bundle?.course.title ?? "Choose a course"}</h1>
      <p className="lede">Required progress counts activities you have finished. A finished activity is not the same as a mastered one.</p>
      {bundle && (
        <>
          <div className="metrics">
            <div className="metric">
              <strong>{bundle.progress.numerator}/{bundle.progress.denominator}</strong>
              <span>Required activities complete</span>
            </div>
            <div className="metric">
              <strong>{formatRatio(bundle.progress.ratio)}</strong>
              <span>{bundle.progress.definition}</span>
            </div>
          </div>
          {bundle.next_activity ? (
            <div className="section">
              <p className="kicker">Next</p>
              <h2>{bundle.next_activity.title}</h2>
              <Link className="solid" to={`/learn/${bundle.next_activity.id}`} style={{ textDecoration: "none" }}>Continue</Link>
            </div>
          ) : (
            <p className="okbox" role="status">The required activities in this course are complete.</p>
          )}
        </>
      )}
    </div>
  );
}

export function ActivityPage({ activityId }: { activityId: string }) {
  const queryClient = useQueryClient();
  const activity = useQuery({ queryKey: ["activity", activityId], queryFn: () => api.activity(activityId) });
  const [attempt, setAttempt] = useState<Attempt | null>(null);
  const [error, setError] = useState("");
  const [answers, setAnswers] = useState<Record<string, Record<string, unknown>>>({});
  const summary = useRef<HTMLDivElement>(null);
  const view = activity.data;
  async function mark(sectionId: string) {
    setError("");
    try {
      await api.completeSection(activityId, sectionId);
      await queryClient.invalidateQueries({ queryKey: ["activity", activityId] });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The section could not be saved.");
    }
  }
  async function begin() {
    setError("");
    try {
      const started = await api.startAttempt(activityId);
      setAttempt(started);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The attempt could not be started.");
    }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!attempt) return;
    setError("");
    try {
      for (const [questionId, response] of Object.entries(answers)) {
        await api.saveResponse(attempt.id, questionId, response);
      }
      const graded = await api.submit(attempt.id);
      setAttempt(graded);
      summary.current?.focus();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The assessment could not be submitted.");
    }
  }
  if (!view) return <p>Loading the activity.</p>;
  return (
    <article>
      <p className="kicker">{view.activity.type.replaceAll("_", " ")}</p>
      <h1>{view.activity.title}</h1>
      <p className="lede">{view.description}</p>
      {view.locked && <p className="error" role="alert">This activity stays locked until the prerequisite activities are complete.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="stack">
        {view.sections.map((section) => (
          <section className="section" key={section.id} aria-labelledby={section.id}>
            <h2 id={section.id}>{section.title}</h2>
            {section.blocks.map((block, index) => <p key={index}>{block.text}</p>)}
            <button className="ghost" type="button" disabled={view.locked} onClick={() => mark(section.id)}>Mark section complete</button>
          </section>
        ))}
      </div>
      {view.questions.length > 0 && !attempt && (
        <p style={{ marginTop: "1rem" }}><button className="solid" type="button" disabled={view.locked} onClick={begin}>Start assessment</button></p>
      )}
      {attempt && attempt.state !== "graded" && (
        <form className="stack" onSubmit={submit} style={{ marginTop: "1rem" }}>
          {attempt.questions.map((item, index) => (
            <fieldset key={item.question.id}>
              <legend>{index + 1}. {item.question.prompt}</legend>
              {item.question.options ? item.question.options.map((option) => (
                <label className="choice" key={option.id}>
                  <input
                    type={item.question.type === "multiple" ? "checkbox" : "radio"}
                    name={item.question.id}
                    value={option.id}
                    onChange={() => {
                      setAnswers((current) => {
                        if (item.question.type === "multiple") {
                          const existing = new Set((current[item.question.id]?.selected as string[]) ?? []);
                          if (existing.has(option.id)) existing.delete(option.id);
                          else existing.add(option.id);
                          return { ...current, [item.question.id]: { selected: [...existing] } };
                        }
                        return { ...current, [item.question.id]: { selected: [option.id] } };
                      });
                    }}
                  />
                  <span>{option.text}</span>
                </label>
              )) : item.question.type === "numerical" ? (
                <label>Your answer
                  <input inputMode="decimal" onChange={(event) => setAnswers((current) => ({ ...current, [item.question.id]: { number: event.target.value } }))} />
                </label>
              ) : (
                <label>Your answer
                  <input onChange={(event) => setAnswers((current) => ({ ...current, [item.question.id]: { text: event.target.value } }))} />
                </label>
              )}
            </fieldset>
          ))}
          <button className="solid" type="submit">Submit assessment</button>
        </form>
      )}
      {attempt?.state === "graded" && (
        <div className="okbox" tabIndex={-1} ref={summary} role="status">
          <h2>Result</h2>
          <p>Score {attempt.raw_score} out of {attempt.max_score}. {attempt.passed ? "This meets the pass threshold." : "This is below the pass threshold."} Completion and mastery are recorded separately.</p>
          {attempt.grade_sync && (
            <p>Gradebook sync: {attempt.grade_sync.status.replaceAll("_", " ")} ({attempt.grade_sync.verification_source.replaceAll("_", " ")}). {attempt.grade_sync.last_error}</p>
          )}
          <ul>
            {attempt.questions.map((item) => (
              <li key={item.question.id}>{item.question.prompt} — {item.correct ? "matched" : "did not match"} the marking guide. {item.feedback}</li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
}

export function IntelligencePage() {
  const courseId = useCourseId();
  const query = useQuery({ queryKey: ["analytics", courseId], queryFn: () => api.analytics(courseId), enabled: Boolean(courseId) });
  const chart = useRef<HTMLDivElement>(null);
  const data = query.data;
  const distribution = useMemo(() => data?.modules ?? [], [data]);
  useEffect(() => {
    if (!chart.current || !data) return;
    const instance = echarts.init(chart.current);
    instance.setOption({
      aria: { enabled: true },
      title: { text: "Required completion by module", textStyle: { fontSize: 14 } },
      tooltip: { trigger: "axis" },
      xAxis: { type: "category", data: distribution.map((item) => item.module) },
      yAxis: { type: "value", max: 1, axisLabel: { formatter: (value: number) => `${Math.round(value * 100)}%` } },
      series: [{ type: "bar", data: distribution.map((item) => item.ratio ?? 0) }],
    });
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(chart.current);
    return () => { observer.disconnect(); instance.dispose(); };
  }, [data, distribution]);
  if (!data) return <p>{query.error instanceof Error ? query.error.message : "Loading analytics."}</p>;
  const metrics = Object.entries(data.metrics).filter((entry): entry is [string, { ratio?: number | null; value?: number | null; definition?: string; numerator?: number; denominator?: number }] => typeof entry[1] === "object" && entry[1] !== null);
  return (
    <div>
      <p className="kicker">Learning intelligence</p>
      <h1>What the records show</h1>
      <p className="lede">{data.caution}</p>
      {data.data_origin === "synthetic_seed" && <p className="fine">These figures are calculated from the Northstar demonstration records.</p>}
      <div className="metrics">
        {metrics.slice(0, 6).map(([name, metric]) => (
          <article className="metric" key={name}>
            <strong>{formatMetric(metric)}</strong>
            <span>{name.replaceAll("_", " ")}</span>
            {"numerator" in metric && metric.numerator !== undefined && (
              <span className="fine">{metric.numerator} of {metric.denominator}</span>
            )}
          </article>
        ))}
      </div>
      <div className="chart" ref={chart} />
      <table>
        <caption>Module completion, with the population used as the denominator</caption>
        <thead><tr><th>Module</th><th>Completed</th><th>Possible</th><th>Rate</th></tr></thead>
        <tbody>
          {data.modules.map((item) => (
            <tr key={item.module}><td>{item.module}</td><td>{item.numerator}</td><td>{item.denominator}</td><td>{formatRatio(item.ratio)}</td></tr>
          ))}
        </tbody>
      </table>
      <h2>Movement along prerequisites</h2>
      <p className="fine">{data.flow.definition} Population: {data.flow.reconciles_to}.</p>
      <table>
        <caption>Learners continuing or stopping along stored prerequisite links</caption>
        <thead><tr><th>From</th><th>To</th><th>Continued</th><th>Stopped after the first</th></tr></thead>
        <tbody>
          {data.flow.edges.map((edge) => (
            <tr key={`${edge.source_title}-${edge.target_title}`}>
              <td>{edge.source_title}</td><td>{edge.target_title}</td><td>{edge.continued}</td><td>{edge.stopped_after_source}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function LabPage() {
  const courseId = useCourseId();
  const atlas = useQuery({ queryKey: ["atlas", courseId], queryFn: () => api.atlas(courseId), enabled: Boolean(courseId) });
  const [activityId, setActivityId] = useState("");
  const questions = useQuery({
    queryKey: ["questions", courseId, activityId],
    queryFn: () => api.questions(courseId, activityId),
    enabled: Boolean(activityId),
  });
  const grades = useQuery({ queryKey: ["grades", courseId], queryFn: () => api.grades(courseId), enabled: Boolean(courseId) });
  const assessments = (atlas.data?.nodes ?? []).filter((node) => node.type !== "lesson");
  return (
    <div>
      <p className="kicker">Assessment lab</p>
      <h1>Scores, not stories</h1>
      <label>Assessment
        <select aria-label="Assessment" value={activityId} onChange={(event) => setActivityId(event.target.value)}>
          <option value="">Choose</option>
          {assessments.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </label>
      {questions.data?.insights.map((insight) => (
        <p className="section" key={insight.text}><strong>{insight.text}</strong><br /><span className="fine">{insight.caution}</span></p>
      ))}
      {questions.data && (
        <table>
          <caption>Question outcomes for submitted attempts</caption>
          <thead><tr><th>Question</th><th>Attempts</th><th>Incorrect</th><th>Incorrect rate</th></tr></thead>
          <tbody>
            {questions.data.questions.map((item) => (
              <tr key={item.question_id}>
                <td>{item.question_id}</td><td>{item.attempts}</td><td>{item.incorrect}</td><td>{formatRatio(item.incorrect_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <h2>Gradebook synchronisation</h2>
      <p className="fine">A LearnOps score is not a Moodle grade until the sync status is verified.</p>
      <GradeTable jobs={grades.data?.jobs ?? []} />
    </div>
  );
}

function GradeTable({ jobs }: { jobs: { id: string; status: string; verification_source: string; raw_score: number; max_score: number; data_origin: string; last_error: string }[] }) {
  const queryClient = useQueryClient();
  return (
    <table>
      <caption>Grade sync jobs for this course</caption>
      <thead><tr><th>Score</th><th>Status</th><th>Evidence</th><th>Origin</th><th></th></tr></thead>
      <tbody>
        {jobs.slice(0, 12).map((job) => (
          <tr key={job.id}>
            <td>{job.raw_score} / {job.max_score}</td>
            <td><span className={`state ${job.status}`}>{job.status.replaceAll("_", " ")}</span></td>
            <td>{job.verification_source.replaceAll("_", " ")}</td>
            <td>{job.data_origin.replaceAll("_", " ")}</td>
            <td>{job.status !== "synced" && job.verification_source !== "synthetic_seed" && (
              <button className="ghost" type="button" onClick={async () => { await api.retryGrade(job.id); await queryClient.invalidateQueries({ queryKey: ["grades"] }); }}>Retry</button>
            )}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function StreamPage() {
  const courseId = useCourseId();
  const query = useQuery({ queryKey: ["events", courseId], queryFn: () => api.events(courseId), enabled: Boolean(courseId) });
  const [current, setCurrent] = useState<string>("");
  const events = query.data?.events ?? [];
  const selected = events.find((item) => item.id === current);
  return (
    <div>
      <p className="kicker">Activity stream</p>
      <h1>Statements, with their delivery state</h1>
      <p className="lede">A statement is an interoperable record. The assessment attempt in LearnOps remains the grade of record until a gradebook sync is verified.</p>
      <table>
        <caption>Recent learning events</caption>
        <thead><tr><th>When</th><th>Verb</th><th>Delivery</th><th>Origin</th></tr></thead>
        <tbody>
          {events.slice(0, 20).map((event) => (
            <tr key={event.id}>
              <td>{new Date(event.created_at).toLocaleString()}</td>
              <td><button className="texty" type="button" onClick={() => setCurrent(event.id)}>{event.verb}</button></td>
              <td><span className={`state ${event.status}`}>{event.status.replaceAll("_", " ")}</span></td>
              <td>{event.data_origin.replaceAll("_", " ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {selected && (
        <pre className="section" tabIndex={0}>{JSON.stringify(selected.statement, null, 2)}</pre>
      )}
    </div>
  );
}

export function HubPage() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const platforms = useQuery({ queryKey: ["platforms"], queryFn: api.platforms });
  return (
    <div>
      <p className="kicker">Integration hub</p>
      <h1>What is actually connected</h1>
      <div className="metrics">
        <article className="metric"><strong>{health.data?.platforms.state.replaceAll("_", " ") ?? "…"}</strong><span>Trusted platform registration</span></article>
        <article className="metric"><strong>{health.data?.lrs.state ?? "…"}</strong><span>Learning record store probe</span></article>
      </div>
      {(platforms.data?.platforms ?? []).length === 0 && <p>No platform is registered yet. The Moodle bootstrap registers the issuer, client, and deployment. Launches from unknown issuers are rejected.</p>}
      {(platforms.data?.platforms ?? []).map((platform) => (
        <article className="section" key={platform.id}>
          <h2>{platform.name}</h2>
          <p>Issuer {platform.issuer}</p>
          <p>Client {platform.client_id}</p>
          <p>Deployments {platform.deployments.join(", ") || "none"}</p>
          <p>Status {platform.status}</p>
        </article>
      ))}
      {platforms.error instanceof Error && <p className="fine">{platforms.error.message}</p>}
    </div>
  );
}

export function AccessibilityPage() {
  const query = useQuery({ queryKey: ["a11y"], queryFn: api.accessibility });
  const data = query.data;
  return (
    <div>
      <p className="kicker">Accessibility lab</p>
      <h1>Checks, with their limits</h1>
      <p className="lede">{data?.conformance_note}</p>
      {(data?.runs ?? []).map((run) => (
        <article className="section" key={run.id}>
          <h2>{run.tool}</h2>
          <p>{run.status}. Violations recorded: {run.violation_count}.</p>
          <p className="fine">{run.note}</p>
        </article>
      ))}
      <h2>Findings</h2>
      <ul>
        {(data?.findings ?? []).map((finding) => (
          <li key={finding.id}><strong>{finding.rule_id}</strong> on {finding.page} ({finding.status}). {finding.description} {finding.remediation}</li>
        ))}
      </ul>
      <h2>Manual checklist</h2>
      <ul>
        {(data?.manual_checks ?? []).map((check) => (
          <li key={check.id}>
            <strong>{check.area}</strong> — {check.result.replaceAll("_", " ")}
            <div className="fine">{check.procedure}</div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function OperationsPage() {
  const summary = useQuery({ queryKey: ["ops"], queryFn: api.operations });
  const failures = useQuery({ queryKey: ["failures"], queryFn: api.failures });
  return (
    <div>
      <p className="kicker">Operations</p>
      <h1>Integration health, without a green wash</h1>
      <div className="metrics">
        {Object.entries(summary.data ?? {}).map(([key, value]) => (
          <article className="metric" key={key}><strong>{value}</strong><span>{key.replaceAll("_", " ")}</span></article>
        ))}
      </div>
      {summary.error instanceof Error && <p className="error">{summary.error.message}</p>}
      <h2>Failures</h2>
      <ul>
        {(failures.data?.failures ?? []).map((failure) => (
          <li key={failure.id}>
            <span className={`state ${failure.retry_state === "open" ? "failed" : "completed"}`}>{failure.category}</span>
            {" "}{failure.message}
            <div className="fine">{failure.component} · {failure.data_origin.replaceAll("_", " ")} · {failure.correlation_id}</div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ReportsPage() {
  const courseId = useCourseId();
  const query = useQuery({ queryKey: ["report", courseId], queryFn: () => api.report(courseId), enabled: Boolean(courseId) });
  const data = query.data;
  return (
    <div>
      <p className="kicker">Report</p>
      <h1>Course evidence</h1>
      {query.error instanceof Error && <p className="error">{query.error.message}</p>}
      {data && (
        <>
          <p>{data.report_note}</p>
          <p className="fine">Origin: {data.data_origin}. {data.caution}</p>
          <a href={`/api/v1/reports/courses/${courseId}/export`}>Download CSV</a>
        </>
      )}
    </div>
  );
}

export function StudioPage() {
  const courseId = useCourseId();
  const atlas = useQuery({ queryKey: ["atlas", courseId], queryFn: () => api.atlas(courseId), enabled: Boolean(courseId) });
  return (
    <div>
      <p className="kicker">Course studio</p>
      <h1>The published path</h1>
      <p className="lede">Publishing creates a version. Later edits do not rewrite attempts that already used an earlier version.</p>
      <ol>
        {(atlas.data?.nodes ?? []).map((node) => (
          <li key={node.id}>{node.position + 1}. {node.title} <span className="fine">{node.status} · {node.required ? "required" : "optional"}</span></li>
        ))}
      </ol>
    </div>
  );
}

export function EnterPage({ onReady }: { onReady: () => void }) {
  const [error, setError] = useState("");
  const secret = import.meta.env.VITE_DEV_LOGIN_SECRET || "local-dev-only";
  async function enter(pseudonym: string) {
    setError("");
    try {
      const ticket = await api.devLogin(pseudonym, secret);
      const me = await api.exchange(ticket.ticket);
      sessionStorage.setItem("learnops-csrf", me.csrf_token);
      onReady();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign-in failed.");
    }
  }
  return (
    <main className="login" id="main">
      <p className="kicker">Northstar Learning Institute</p>
      <h1>Open a demonstration session</h1>
      <p className="lede">Use a local profile while Moodle is not launching the tool. A session that arrives from Moodle is labelled separately.</p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="personas">
        <button className="card" type="button" onClick={() => enter("learner-01")}><strong>Imani Abebe</strong><div className="fine">Learner · required work complete</div></button>
        <button className="card" type="button" onClick={() => enter("learner-03")}><strong>Sofia Costa</strong><div className="fine">Learner · assessment still open</div></button>
        <button className="card" type="button" onClick={() => enter("instructor-amira")}><strong>Amira Shah</strong><div className="fine">Instructor · DA101</div></button>
        <button className="card" type="button" onClick={() => enter("admin-nia")}><strong>Nia Okeke</strong><div className="fine">Administrator</div></button>
      </div>
    </main>
  );
}
