import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Navigate, Route, Routes, useParams, useSearchParams } from "react-router-dom";
import { api } from "./api";
import {
  AccessibilityPage,
  ActivityPage,
  AtlasPage,
  EnterPage,
  HubPage,
  IntelligencePage,
  LabPage,
  LearnHome,
  OperationsPage,
  ReportsPage,
  StreamPage,
  StudioPage,
} from "./pages";
import { Shell } from "./shell";
import { useUi } from "./store";

export function App() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: false });
  const setPalette = useUi((state) => state.setPalette);
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setPalette]);

  if (me.isLoading) return <main id="main" className="login"><p>Opening LearnOps.</p></main>;
  if (me.isError) {
    return (
      <Routes>
        <Route path="/session/established" element={<Establish onReady={() => queryClient.invalidateQueries({ queryKey: ["me"] })} />} />
        <Route path="*" element={<EnterPage onReady={() => queryClient.invalidateQueries({ queryKey: ["me"] })} />} />
      </Routes>
    );
  }
  const person = me.data;
  if (!person) return null;
  return (
    <Shell me={person}>
      <Routes>
        <Route path="/" element={<AtlasPage />} />
        <Route path="/learn" element={<LearnHome />} />
        <Route path="/learn/:activityId" element={<ActivityRoute />} />
        <Route path="/studio" element={<StudioPage />} />
        <Route path="/studio/select" element={<StudioPage />} />
        <Route path="/lab" element={<LabPage />} />
        <Route path="/intelligence" element={<IntelligencePage />} />
        <Route path="/stream" element={<StreamPage />} />
        <Route path="/integration" element={<HubPage />} />
        <Route path="/accessibility" element={<AccessibilityPage />} />
        <Route path="/operations" element={<OperationsPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/session/established" element={<Establish onReady={() => queryClient.invalidateQueries({ queryKey: ["me"] })} />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Shell>
  );
}

function ActivityRoute() {
  const { activityId } = useParams();
  if (!activityId) return <Navigate to="/learn" replace />;
  return <ActivityPage activityId={activityId} />;
}

function Establish({ onReady }: { onReady: () => void }) {
  const [params] = useSearchParams();
  const ticket = params.get("ticket");
  const next = params.get("next") || "/";
  useEffect(() => {
    if (!ticket) return;
    void api.exchange(ticket).then((person) => {
      sessionStorage.setItem("learnops-csrf", person.csrf_token);
      onReady();
      window.history.replaceState({}, "", next);
      window.location.assign(next);
    });
  }, [ticket, next, onReady]);
  return <main id="main" className="login"><p role="status">Confirming the launch.</p></main>;
}
