export type Course = {
  id: string;
  code: string;
  title: string;
  summary: string;
  data_origin: string;
};

export type Me = {
  id: string;
  display_name: string;
  role: string;
  pseudonym: string;
  csrf_token: string;
  session: { source: string; course_id: string | null; activity_id: string | null; message_type: string };
};

export type AtlasNode = {
  id: string;
  title: string;
  type: string;
  module: string;
  position: number;
  required: boolean;
  status: string;
  state: string;
  completed: boolean;
  mastered: boolean;
  class_completed?: number;
  class_enrolled?: number;
};

export type Metric = {
  numerator?: number;
  denominator?: number;
  ratio?: number | null;
  value?: number | null;
  definition?: string;
  source?: string;
  sample_size?: number;
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("accept", "application/json");
  const csrf = sessionStorage.getItem("learnops-csrf");
  if (csrf && init.method && init.method !== "GET") headers.set("x-csrf-token", csrf);
  if (init.body && !headers.has("content-type")) headers.set("content-type", "application/json");
  const response = await fetch(path, { ...init, headers, credentials: "include" });
  if (response.status === 401 && !path.includes("/system/") && !path.endsWith("/me")) {
    if (window.location.pathname !== "/") {
      window.location.assign("/");
    }
    throw new Error("Sign in required");
  }
  const text = await response.text();
  const body = text ? JSON.parse(text) : null;
  if (!response.ok) {
    const message = body?.error?.message || body?.detail?.message || response.statusText;
    throw new Error(message);
  }
  return body as T;
}

export const api = {
  health: () => request<{ dev_login: boolean; lrs: { state: string }; platforms: { state: string } }>("/api/v1/system/health"),
  devLogin: (pseudonym: string, secret: string) =>
    request<{ ticket: string }>("/api/v1/system/dev-login", {
      method: "POST",
      body: JSON.stringify({ pseudonym, secret }),
    }),
  exchange: (ticket: string) => request<Me>("/api/v1/system/exchange", { method: "POST", body: JSON.stringify({ ticket }) }),
  me: () => request<Me>("/api/v1/me"),
  logout: () => request<{ ok: boolean }>("/api/v1/system/logout", { method: "POST" }),
  courses: () => request<{ courses: Course[] }>("/api/v1/courses"),
  course: (id: string) => request<CourseBundle>(`/api/v1/courses/${id}`),
  atlas: (id: string) => request<Atlas>(`/api/v1/courses/${id}/atlas`),
  analytics: (id: string) => request<Analytics>(`/api/v1/courses/${id}/analytics`),
  questions: (courseId: string, activityId: string) =>
    request<QuestionAnalysis>(`/api/v1/courses/${courseId}/activities/${activityId}/questions`),
  roster: (id: string) => request<Roster>(`/api/v1/courses/${id}/roster`),
  refreshRoster: (id: string) => request<{ status: string; message?: string }>(`/api/v1/courses/${id}/roster/refresh`, { method: "POST" }),
  activity: (id: string) => request<ActivityView>(`/api/v1/activities/${id}`),
  completeSection: (id: string, sectionId: string) =>
    request<{ progress: Progress | null }>(`/api/v1/activities/${id}/sections`, {
      method: "POST",
      body: JSON.stringify({ section_id: sectionId }),
    }),
  startAttempt: (id: string) => request<Attempt>(`/api/v1/activities/${id}/attempts`, { method: "POST" }),
  saveResponse: (attemptId: string, questionId: string, response: Record<string, unknown>) =>
    request(`/api/v1/attempts/${attemptId}/responses`, {
      method: "PUT",
      body: JSON.stringify({ question_id: questionId, response }),
    }),
  submit: (attemptId: string) => request<Attempt>(`/api/v1/attempts/${attemptId}/submit`, { method: "POST" }),
  events: (courseId?: string) => request<{ events: LearningEvent[] }>(`/api/v1/learning-events${courseId ? `?course_id=${courseId}` : ""}`),
  retryEvent: (id: string) => request<{ status: string }>(`/api/v1/learning-events/${id}/retry`, { method: "POST" }),
  grades: (courseId?: string) => request<{ jobs: GradeJob[] }>(`/api/v1/grade-sync${courseId ? `?course_id=${courseId}` : ""}`),
  retryGrade: (id: string) => request<{ status: string; last_error: string }>(`/api/v1/grade-sync/${id}/retry`, { method: "POST" }),
  platforms: () => request<{ platforms: Platform[] }>("/api/v1/platforms"),
  failures: () => request<{ failures: Failure[] }>("/api/v1/operations/failures"),
  operations: () => request<Record<string, number>>("/api/v1/operations/summary"),
  accessibility: () => request<A11y>("/api/v1/accessibility/runs"),
  saveCheck: (id: string, result: string, notes: string) =>
    request(`/api/v1/accessibility/checks/${id}`, { method: "PATCH", body: JSON.stringify({ result, notes }) }),
  report: (courseId: string) => request<Analytics>(`/api/v1/reports/courses/${courseId}`),
  search: (q: string) => request<{ courses: SearchHit[]; activities: SearchHit[] }>(`/api/v1/search?q=${encodeURIComponent(q)}`),
  deepLink: (activityIds: string[]) =>
    request<{ action: string; fields: { JWT: string } }>("/api/v1/lti/deep-link", {
      method: "POST",
      body: JSON.stringify({ activity_ids: activityIds }),
    }),
};

export type CourseBundle = {
  course: Course;
  progress: { numerator: number; denominator: number; ratio: number | null; definition: string; optional_completed: number; optional_total: number };
  next_activity: { id: string; title: string; type: string } | null;
  atlas: Atlas;
};

export type Atlas = {
  nodes: AtlasNode[];
  edges: { source: string; target: string; kind: string; rule: string }[];
  viewer: string;
  note: string;
};

export type Analytics = {
  data_origin: string;
  caution: string;
  metrics: Record<string, Metric | number | null>;
  modules: { module: string; numerator: number; denominator: number; ratio: number | null; definition: string; sample_size: number }[];
  objectives: { code: string; statement: string; aligned_activities: number; graded_attempts: number; mean_score: number | null; definition: string }[];
  flow: { definition: string; edges: { source_title: string; target_title: string; continued: number; stopped_after_source: number; population: number }[]; reconciles_to: number };
  report_note?: string;
};

export type QuestionAnalysis = {
  attempt_count: number;
  questions: { question_id: string; attempts: number; incorrect: number; incorrect_rate: number | null; common_incorrect: { value: string; count: number }[] }[];
  insights: { text: string; caution: string }[];
  score_distribution: { label: string; count: number }[];
};

export type Roster = {
  members: { user_id: string; display_name: string; pseudonym: string; role: string; section: string; status: string; source: string }[];
  last_sync: { status: string; error: string; users_processed: number } | null;
};

export type ActivityView = {
  activity: { id: string; title: string; type: string; required: boolean; estimated_minutes: number };
  description: string;
  sections: { id: string; title: string; blocks: { type: string; text: string }[] }[];
  questions: { id: string; type: string; prompt: string; options?: { id: string; text: string }[] }[];
  settings: { pass_threshold?: number; attempt_limit?: number };
  locked: boolean;
  progress: Progress | null;
};

export type Progress = { state: string; completed: boolean; mastered: boolean; score_ratio: number | null };

export type Attempt = {
  id: string;
  state: string;
  raw_score: number | null;
  max_score: number | null;
  normalised_score: number | null;
  passed: boolean | null;
  questions: {
    question: { id: string; type: string; prompt: string; options?: { id: string; text: string }[] };
    response: Record<string, unknown> | null;
    feedback?: string;
    correct?: boolean;
    awarded?: number;
  }[];
  grade_sync: { status: string; verification_source: string; last_error: string; data_origin: string } | null;
};

export type LearningEvent = {
  id: string;
  statement_id: string;
  verb: string;
  status: string;
  data_origin: string;
  created_at: string;
  last_error: string;
  statement: Record<string, unknown>;
};

export type GradeJob = {
  id: string;
  status: string;
  verification_source: string;
  raw_score: number;
  max_score: number;
  last_error: string;
  data_origin: string;
  activity_id: string;
};

export type Platform = { id: string; name: string; issuer: string; client_id: string; status: string; deployments: string[] };
export type Failure = { id: string; component: string; category: string; message: string; correlation_id: string; data_origin: string; retry_state: string };
export type A11y = {
  runs: { id: string; tool: string; status: string; note: string; violation_count: number; pages: string[] }[];
  findings: { id: string; page: string; rule_id: string; impact: string; description: string; remediation: string; status: string }[];
  manual_checks: { id: string; area: string; procedure: string; result: string }[];
  conformance_note: string;
};
export type SearchHit = { kind: string; id: string; title: string; code?: string; course_id?: string; type?: string };
