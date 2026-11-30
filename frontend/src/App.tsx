import { Suspense, lazy } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/layout/AppShell";
import { LoadingState } from "./components/ui/StateBlock";

const HomePage = lazy(() => import("./pages/HomePage").then((m) => ({ default: m.HomePage })));
const ProjectsPage = lazy(() =>
  import("./pages/ProjectsPage").then((m) => ({ default: m.ProjectsPage }))
);
const CreateProjectPage = lazy(() =>
  import("./pages/CreateProjectPage").then((m) => ({ default: m.CreateProjectPage }))
);
const ProjectOverviewPage = lazy(() =>
  import("./pages/ProjectOverviewPage").then((m) => ({ default: m.ProjectOverviewPage }))
);
const LiteraturePage = lazy(() =>
  import("./pages/LiteraturePage").then((m) => ({ default: m.LiteraturePage }))
);
const PaperReaderPage = lazy(() =>
  import("./pages/PaperReaderPage").then((m) => ({ default: m.PaperReaderPage }))
);
const ResearchIntelligencePage = lazy(() =>
  import("./pages/ResearchIntelligencePage").then((m) => ({
    default: m.ResearchIntelligencePage,
  }))
);
const DatasetsPage = lazy(() =>
  import("./pages/DatasetsPage").then((m) => ({ default: m.DatasetsPage }))
);
const ExperimentsPage = lazy(() =>
  import("./pages/ExperimentsPage").then((m) => ({ default: m.ExperimentsPage }))
);
const ResultsPage = lazy(() =>
  import("./pages/ResultsPage").then((m) => ({ default: m.ResultsPage }))
);
const ManuscriptPage = lazy(() =>
  import("./pages/ManuscriptPage").then((m) => ({ default: m.ManuscriptPage }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Suspense fallback={<LoadingState label="Loading workspace..." />}>
          <Routes>
          <Route
            path="/"
            element={
              <AppShell>
                <HomePage />
              </AppShell>
            }
          />
          <Route
            path="/projects"
            element={
              <AppShell>
                <ProjectsPage />
              </AppShell>
            }
          />
          <Route
            path="/projects/new"
            element={
              <AppShell>
                <CreateProjectPage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId"
            element={
              <AppShell>
                <ProjectOverviewPage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId/literature"
            element={
              <AppShell>
                <LiteraturePage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId/literature/:documentId"
            element={
              <AppShell>
                <PaperReaderPage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId/intelligence"
            element={
              <AppShell>
                <ResearchIntelligencePage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId/datasets"
            element={
              <AppShell>
                <DatasetsPage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId/experiments"
            element={
              <AppShell>
                <ExperimentsPage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId/results"
            element={
              <AppShell>
                <ResultsPage />
              </AppShell>
            }
          />
          <Route
            path="/projects/:projectId/manuscript"
            element={
              <AppShell>
                <ManuscriptPage />
              </AppShell>
            }
          />
          <Route
            path="/settings"
            element={
              <AppShell>
                <SettingsPage />
              </AppShell>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
