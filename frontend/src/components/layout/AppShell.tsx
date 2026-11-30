import { useState, type ReactNode } from "react";
import {
  BarChart3,
  BookOpen,
  Database,
  FileText,
  FlaskConical,
  FolderKanban,
  Home,
  LayoutDashboard,
  Menu,
  Plus,
  Settings,
  Sparkles,
  X,
} from "lucide-react";
import { Link, NavLink, useLocation, useNavigate, useParams } from "react-router-dom";
import { useHealthQuery, useProjectQuery, useProjectsQuery } from "../../api/projects";
import { CreateProjectDialog } from "../projects/CreateProjectDialog";
import { Button } from "../ui/Button";

function getBreadcrumbs(pathname: string, projectName?: string): string[] {
  if (pathname === "/") {
    return ["Home"];
  }
  if (pathname === "/projects") {
    return ["Research Projects"];
  }
  if (pathname === "/projects/new") {
    return ["Research Projects", "New Project"];
  }
  if (pathname === "/settings") {
    return ["Settings"];
  }
  if (pathname.startsWith("/projects/")) {
    if (pathname.includes("/literature/")) {
      return ["Research Projects", projectName ?? "Project", "Literature", "Paper Reader"];
    }
    if (pathname.endsWith("/literature")) {
      return ["Research Projects", projectName ?? "Project", "Literature Library"];
    }
    if (pathname.endsWith("/intelligence")) {
      return ["Research Projects", projectName ?? "Project", "Research Intelligence"];
    }
    if (pathname.endsWith("/datasets")) {
      return ["Research Projects", projectName ?? "Project", "Datasets"];
    }
    if (pathname.endsWith("/experiments")) {
      return ["Research Projects", projectName ?? "Project", "Experiments"];
    }
    if (pathname.endsWith("/results")) {
      return ["Research Projects", projectName ?? "Project", "Results & Analysis"];
    }
    if (pathname.endsWith("/manuscript")) {
      return ["Research Projects", projectName ?? "Project", "Manuscript"];
    }
    return ["Research Projects", projectName ?? "Project Overview"];
  }
  return ["ResearchPilot"];
}

export function AppShell({ children }: { children: ReactNode }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [createDialogOpen, setCreateDialogOpen] = useState(false);

  const location = useLocation();
  const navigate = useNavigate();
  const { projectId } = useParams<{ projectId?: string }>();

  const healthQuery = useHealthQuery();
  const activeProjectsQuery = useProjectsQuery("active");
  const currentProjectQuery = useProjectQuery(projectId);

  const activeProjects = activeProjectsQuery.data?.items ?? [];
  const breadcrumbs = getBreadcrumbs(location.pathname, currentProjectQuery.data?.name);

  const healthDotClass = healthQuery.isLoading
    ? "loading"
    : healthQuery.data?.status === "ok"
      ? "ok"
      : "error";
  const healthLabel = healthQuery.isLoading
    ? "Checking backend..."
    : healthQuery.data?.status === "ok"
      ? "Backend connected"
      : "Backend unreachable";

  return (
    <div className="rp-shell">
      {sidebarOpen && (
        <div className="rp-sidebar-backdrop" onClick={() => setSidebarOpen(false)} aria-hidden="true" />
      )}

      <aside className={`rp-sidebar ${sidebarOpen ? "open" : ""}`} aria-label="Main navigation">
        <div className="rp-sidebar-top">
          <div className="rp-brand">
            <Link
              to="/"
              onClick={() => setSidebarOpen(false)}
              style={{ display: "flex", alignItems: "center", gap: 10, flex: 1 }}
            >
              <span className="rp-brand-mark">RP</span>
              <div>
                <div className="rp-brand-title">ResearchPilot</div>
                <div className="rp-brand-sub">Local-first workspace</div>
              </div>
            </Link>
            <Button
              variant="ghost"
              size="sm"
              className="rp-mobile-menu-btn"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close navigation"
            >
              <X size={16} />
            </Button>
          </div>

          <div className="rp-nav-section" style={{ marginTop: 0 }}>
            <div className="rp-nav-label">Workspace</div>
            <nav className="rp-nav-list">
              <NavLink
                to="/"
                end
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
              >
                <span className="rp-nav-item-left">
                  <Home size={16} />
                  <span>Home</span>
                </span>
              </NavLink>
              <NavLink
                to="/projects"
                end
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
              >
                <span className="rp-nav-item-left">
                  <FolderKanban size={16} />
                  <span>Projects</span>
                </span>
                {activeProjectsQuery.data && (
                  <span className="rp-nav-pill">{activeProjectsQuery.data.total}</span>
                )}
              </NavLink>
              <NavLink
                to="/settings"
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
              >
                <span className="rp-nav-item-left">
                  <Settings size={16} />
                  <span>Settings</span>
                </span>
              </NavLink>
            </nav>
          </div>

          {projectId && (
            <div className="rp-nav-section">
              <div className="rp-nav-label">
                {currentProjectQuery.data?.name ?? "Active Project"}
              </div>
              <nav className="rp-nav-list">
                <NavLink
                  to={`/projects/${projectId}`}
                  end
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
                >
                  <span className="rp-nav-item-left">
                    <LayoutDashboard size={16} />
                    <span>Overview</span>
                  </span>
                </NavLink>
                <NavLink
                  to={`/projects/${projectId}/literature`}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
                >
                  <span className="rp-nav-item-left">
                    <BookOpen size={16} />
                    <span>Literature</span>
                  </span>
                </NavLink>
                <NavLink
                  to={`/projects/${projectId}/intelligence`}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
                >
                  <span className="rp-nav-item-left">
                    <Sparkles size={16} />
                    <span>Intelligence</span>
                  </span>
                </NavLink>
                <NavLink
                  to={`/projects/${projectId}/datasets`}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
                >
                  <span className="rp-nav-item-left">
                    <Database size={16} />
                    <span>Datasets</span>
                  </span>
                </NavLink>
                <NavLink
                  to={`/projects/${projectId}/experiments`}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
                >
                  <span className="rp-nav-item-left">
                    <FlaskConical size={16} />
                    <span>Experiments</span>
                  </span>
                </NavLink>
                <NavLink
                  to={`/projects/${projectId}/results`}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
                >
                  <span className="rp-nav-item-left">
                    <BarChart3 size={16} />
                    <span>Results</span>
                  </span>
                </NavLink>
                <NavLink
                  to={`/projects/${projectId}/manuscript`}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) => `rp-nav-item ${isActive ? "active" : ""}`}
                >
                  <span className="rp-nav-item-left">
                    <FileText size={16} />
                    <span>Manuscript</span>
                  </span>
                </NavLink>
              </nav>
            </div>
          )}
        </div>

        <div className="rp-sidebar-footer">
          <Link to="/settings" className="rp-health-pill" onClick={() => setSidebarOpen(false)}>
            <span className={`rp-health-dot ${healthDotClass}`} />
            <span>{healthLabel}</span>
          </Link>
        </div>
      </aside>

      <div className="rp-main-col">
        <header className="rp-topbar">
          <div className="rp-topbar-left">
            <Button
              variant="ghost"
              size="sm"
              className="rp-mobile-menu-btn"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={18} />
            </Button>

            <div className="rp-breadcrumbs" aria-label="Breadcrumb">
              {breadcrumbs.map((crumb, index) => (
                <span key={`${crumb}-${index}`} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  {index > 0 && <span>/</span>}
                  {index === breadcrumbs.length - 1 ? <strong>{crumb}</strong> : <span>{crumb}</span>}
                </span>
              ))}
            </div>
          </div>

          <div className="rp-topbar-right">
            <label htmlFor="project-switcher" className="rp-label" style={{ display: "none" }}>
              Switch project
            </label>
            <select
              id="project-switcher"
              aria-label="Switch active project"
              className="rp-select"
              style={{ width: 220, height: 34, padding: "0 10px" }}
              value={projectId ?? ""}
              onChange={(e) => {
                const value = e.target.value;
                if (value === "__all__") {
                  navigate("/projects");
                } else if (value) {
                  navigate(`/projects/${value}`);
                }
              }}
            >
              <option value="" disabled>
                {activeProjects.length > 0 ? "Switch project..." : "No active projects"}
              </option>
              {activeProjects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
              <option value="__all__">View all projects...</option>
            </select>

            <Button variant="primary" size="sm" onClick={() => setCreateDialogOpen(true)}>
              <Plus size={15} />
              New project
            </Button>
          </div>
        </header>

        <main className="rp-content">{children}</main>
      </div>

      <CreateProjectDialog open={createDialogOpen} onClose={() => setCreateDialogOpen(false)} />
    </div>
  );
}
