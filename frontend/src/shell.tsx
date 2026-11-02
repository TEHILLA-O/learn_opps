import { useQuery } from "@tanstack/react-query";
import { FormEvent, ReactNode, useEffect, useState } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { api, Course, Me, SearchHit } from "./api";
import { useUi } from "./store";

const WORKSPACES = [
  ["/", "Atlas"],
  ["/learn", "Learning"],
  ["/studio", "Course Studio"],
  ["/lab", "Assessment Lab"],
  ["/intelligence", "Intelligence"],
  ["/stream", "Activity Stream"],
  ["/integration", "Integration Hub"],
  ["/accessibility", "Accessibility Lab"],
  ["/operations", "Operations"],
  ["/reports", "Reports"],
] as const;

export function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const ui = useUi();
  const courses = useQuery({ queryKey: ["courses"], queryFn: api.courses });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const list = courses.data?.courses ?? [];
  useEffect(() => {
    if (!ui.courseId && list[0]) ui.setCourseId(list[0].id);
  }, [list, ui]);
  const course = list.find((item) => item.id === ui.courseId);
  const lrs = health.data?.lrs.state;
  const platform = health.data?.platforms.state;

  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      {me.session.source === "dev" && (
        <div className="banner" role="status">Local demonstration session. This is not an LTI launch from Moodle.</div>
      )}
      {me.session.source === "lti" && (
        <div className="banner" role="status">Opened from the learning management system.</div>
      )}
      <header className="ribbon">
        <p className="wordmark">Learn<span>Ops</span></p>
        <label>
          <span className="sr-only">Course</span>
          <select
            aria-label="Current course"
            value={ui.courseId}
            onChange={(event) => ui.setCourseId(event.target.value)}
          >
            {list.map((item) => (
              <option key={item.id} value={item.id}>{item.code} · {item.title}</option>
            ))}
          </select>
        </label>
        <Search />
        <span className="pill"><span className={`dot ${lrs === "working" ? "ok" : lrs === "unavailable" || lrs === "failed" ? "bad" : ""}`} /> LRS {lrs ?? "…"}</span>
        <span className="pill"><span className={`dot ${platform === "configured" ? "ok" : ""}`} /> LMS {platform === "configured" ? "registered" : "not configured"}</span>
        <button className="ghost" type="button" onClick={() => ui.setPalette(true)}>Commands</button>
        <button className="ghost" type="button" onClick={() => ui.setTheme(ui.theme === "light" ? "dark" : "light")}>
          {ui.theme === "light" ? "Dark" : "Light"}
        </button>
        <span>{me.display_name}</span>
        <button
          className="texty"
          type="button"
          onClick={() => {
            void api.logout().finally(() => {
              sessionStorage.removeItem("learnops-csrf");
              window.location.assign("/");
            });
          }}
        >
          Sign out
        </button>
      </header>
      <nav className="spine" aria-label="Workspaces">
        {WORKSPACES.filter(([path]) => me.role !== "learner" || path === "/" || path === "/learn" || path === "/stream").map(([path, label]) => (
          <NavLink key={path} to={path} end={path === "/"}>
            {label}
          </NavLink>
        ))}
      </nav>
      <div className="workspace">
        <main id="main" className="canvas">{children}</main>
        <aside className="inspector" aria-label="Context">
          <p className="kicker">Inspector</p>
          <h2>{course?.code ?? "Course"}</h2>
          <p>{course?.summary}</p>
          {course?.data_origin === "synthetic_seed" && (
            <p className="fine">Demonstration cohort stored in LearnOps. Live Moodle writes are labelled separately.</p>
          )}
          <p>{ui.inspector}</p>
        </aside>
      </div>
      {ui.palette && <Palette courses={list} onClose={() => ui.setPalette(false)} />}
    </>
  );
}

function Search() {
  const [q, setQ] = useState("");
  const navigate = useNavigate();
  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!q.trim()) return;
    const result = await api.search(q.trim());
    const hit = result.activities[0] ?? result.courses[0];
    if (!hit) return;
    if (hit.kind === "course") navigate(`/?course=${hit.id}`);
    else navigate(`/learn/${hit.id}`);
  }
  return (
    <form className="grow" onSubmit={onSubmit} role="search">
      <input aria-label="Search courses and activities" placeholder="Search" value={q} onChange={(event) => setQ(event.target.value)} />
    </form>
  );
}

function Palette({ courses, onClose }: { courses: Course[]; onClose: () => void }) {
  const [q, setQ] = useState("");
  const navigate = useNavigate();
  const [hits, setHits] = useState<SearchHit[]>([]);
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  useEffect(() => {
    if (q.trim().length < 2) {
      setHits([]);
      return;
    }
    const handle = window.setTimeout(() => {
      void api.search(q.trim()).then((result) => setHits([...result.courses, ...result.activities]));
    }, 150);
    return () => window.clearTimeout(handle);
  }, [q]);
  return (
    <div className="palette" role="presentation" onMouseDown={onClose}>
      <form role="dialog" aria-label="Command palette" onMouseDown={(event) => event.stopPropagation()} onSubmit={(event) => event.preventDefault()}>
        <input autoFocus aria-label="Command" placeholder="Find a course, activity, or workspace" value={q} onChange={(event) => setQ(event.target.value)} />
        <div>
          {WORKSPACES.filter((item) => item[1].toLowerCase().includes(q.toLowerCase())).map(([path, label]) => (
            <button key={path} className="linkish" type="button" onClick={() => { navigate(path); onClose(); }}>{label}</button>
          ))}
          {courses.filter((course) => course.title.toLowerCase().includes(q.toLowerCase())).map((course) => (
            <button key={course.id} className="linkish" type="button" onClick={() => { useUi.getState().setCourseId(course.id); navigate("/"); onClose(); }}>
              Course · {course.title}
            </button>
          ))}
          {hits.map((hit) => (
            <Link key={`${hit.kind}-${hit.id}`} to={hit.kind === "activity" ? `/learn/${hit.id}` : "/"} onClick={onClose}>
              {hit.kind} · {hit.title}
            </Link>
          ))}
        </div>
      </form>
    </div>
  );
}

export function useCourseId() {
  return useUi((state) => state.courseId);
}
