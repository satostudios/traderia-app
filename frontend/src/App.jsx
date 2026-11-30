import { useState, useEffect, Component, lazy, Suspense } from "react";
import { QueryClient, QueryClientProvider, useQuery, useIsFetching } from "@tanstack/react-query";
import { MotionConfig } from "framer-motion";
import {
  LayoutGrid, Globe2, Trophy, FlaskConical, CalendarDays, Activity, KeyRound,
  Coins, Sun, Moon, LogOut, Menu, RefreshCw, Wallet, ShieldCheck, Settings2,
} from "lucide-react";
import Dashboard from "./components/Dashboard";
import LoginScreen from "./components/LoginScreen";
import Logo from "./components/art/Logo";
import AcceptGate from "./components/legal/AcceptGate";
import { apiClient } from "./api/client";

const CarteirasView = lazy(() => import("./components/carteiras/CarteirasView"));
const AdminView = lazy(() => import("./components/AdminView"));
const LegalModal = lazy(() => import("./components/legal/LegalModal"));

const queryClient = new QueryClient();

class ErrorBoundary extends Component {
  state = { hasError: false, error: null };
  static getDerivedStateFromError(error) { return { hasError: true, error }; }
  render() {
    if (this.state.hasError) {
      return (
        <div className="state">
          <h2>O painel parou de responder</h2>
          <p>{this.state.error?.message || "Erro desconhecido"}</p>
          <button className="btn-ghost" onClick={() => this.setState({ hasError: false })}>Recarregar painel</button>
        </div>
      );
    }
    return this.props.children;
  }
}

// Itens da barra lateral: "view" troca a aba da página, "panel" abre um modal
const NAV = [
  { title: "Visão geral", items: [
    { id: "painel",   label: "Painel",          icon: LayoutGrid, view: "painel" },
    { id: "mercados", label: "Mercados",        icon: Globe2,     view: "mercados" },
  ]},
  { title: "Análises", items: [
    { id: "carteiras", label: "Carteiras", icon: Wallet, view: "carteiras" },
    { id: "tips",     label: "Melhores ativos", icon: Trophy,       panel: "tips" },
    { id: "backtest", label: "Backtest",        icon: FlaskConical, panel: "backtest" },
    { id: "history",  label: "Histórico",       icon: CalendarDays, panel: "history" },
  ]},
  { title: "IAs", items: [
    { id: "performance", label: "Desempenho", icon: Activity, panel: "performance" },
    { id: "myais",       label: "Minhas IAs", icon: KeyRound, panel: "myais" },
    { id: "custos",      label: "Custos",     icon: Coins,    view: "custos" },
  ]},
];

const VIEW_LABEL = { painel: "Painel", mercados: "Mercados", custos: "Custos", carteiras: "Carteiras", admin: "Admin" };

function Sidebar({ panel, view, onNavigate, theme, onToggleTheme, onLegal, isAdmin }) {
  return (
    <aside className="sidebar" aria-label="Navegação">
      <div className="brand">
        <Logo size={30} />
        <div>
          <div className="brand-name">TraderIA</div>
          <div className="brand-sub">12 bolsas, várias IAs</div>
        </div>
      </div>

      {NAV.map(group => (
        <nav key={group.title} className="nav-group">
          <div className="nav-title">{group.title}</div>
          {group.items.map(({ id, label, icon: Icon, ...action }) => (
            <button key={id} className="nav-item" onClick={() => onNavigate(action)}
              aria-current={(panel ? action.panel === panel : action.view === view) ? "page" : undefined}>
              <Icon size={17} /> {label}
            </button>
          ))}
        </nav>
      ))}

      <div className="nav-foot">
        {isAdmin && (
          <button className="nav-item" onClick={() => onNavigate({ view: "admin" })}
            aria-current={view === "admin" ? "page" : undefined}>
            <Settings2 size={17} /> Administração
          </button>
        )}
        <button className="nav-item" onClick={onLegal}>
          <ShieldCheck size={17} /> Privacidade e termos
        </button>
        <button className="nav-item" onClick={onToggleTheme}>
          {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
          {theme === "dark" ? "Tema claro" : "Tema escuro"}
        </button>
        <button className="nav-item" onClick={() => apiClient.logout()}>
          <LogOut size={17} /> Sair
        </button>
      </div>
    </aside>
  );
}

function Topbar({ onMenu, view }) {
  const { data, refetch } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => apiClient.get("/dashboard"),
    refetchInterval: 1000 * 60 * 5,
  });
  const fetching = useIsFetching({ queryKey: ["dashboard"] }) > 0;
  const when = data?.generated_at ? new Date(data.generated_at) : null;

  return (
    <header className="topbar">
      <button className="icon-btn menu-btn" onClick={onMenu} aria-label="Abrir menu"><Menu size={17} /></button>
      <div className="crumbs">Visão geral <span aria-hidden>/</span> <strong>{VIEW_LABEL[view]}</strong></div>
      <div className="topbar-meta">
        {when && (
          <span className="when">
            <span className="when-long">Análise de </span>{when.toLocaleDateString("pt-BR")}<span className="when-long"> às</span> {when.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}
          </span>
        )}
        <button className="icon-btn" onClick={() => refetch()} aria-label="Atualizar dados">
          <RefreshCw size={15} className={fetching ? "animate-spin" : ""} />
        </button>
      </div>
    </header>
  );
}

export default function App() {
  const [theme, setTheme] = useState(() => localStorage.getItem("theme") || "dark");
  const [authed, setAuthed] = useState(() => !!localStorage.getItem("traderia_token"));
  const [panel, setPanel] = useState(null);
  const [view, setView] = useState("painel");
  const [marketKey, setMarketKey] = useState("brasil");
  const [navOpen, setNavOpen] = useState(false);
  const [legal, setLegal] = useState(null);   // null | "termos" | "privacidade" | "riscos" | "dados"
  const [isAdmin, setIsAdmin] = useState(false);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme === "light" ? "light" : "");
    localStorage.setItem("theme", theme);
  }, [theme]);

  useEffect(() => {
    if (!authed) return;
    apiClient.get("/admin/me").then(r => setIsAdmin(!!r?.is_admin)).catch(() => setIsAdmin(false));
  }, [authed]);

  if (!authed) return <LoginScreen onLogin={() => setAuthed(true)} />;

  const navigate = ({ panel: p, view: v }) => {
    setNavOpen(false);
    if (p) { setPanel(p); return; }
    setPanel(null);
    setView(v);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const openView = (v) => { setView(v); window.scrollTo({ top: 0, behavior: "smooth" }); };

  return (
    <AcceptGate>
    <QueryClientProvider client={queryClient}>
      <MotionConfig reducedMotion="user">
      <div className={`shell${navOpen ? " nav-open" : ""}`}>
        <Sidebar panel={panel} view={view} onNavigate={navigate} theme={theme}
          onToggleTheme={() => setTheme(t => (t === "dark" ? "light" : "dark"))}
          onLegal={() => { setNavOpen(false); setLegal("termos"); }} isAdmin={isAdmin} />
        <div className="backdrop" onClick={() => setNavOpen(false)} />
        <div className="main">
          <Topbar onMenu={() => setNavOpen(true)} view={view} />
          <main className="content">
            <ErrorBoundary>
              <Dashboard panel={panel} setPanel={setPanel} view={view} setView={openView}
                marketKey={marketKey} setMarketKey={setMarketKey} />
              {view === "carteiras" && (
                <Suspense fallback={<div className="state"><p>Carregando carteiras…</p></div>}>
                  <CarteirasView />
                </Suspense>
              )}
              {view === "admin" && isAdmin && (
                <Suspense fallback={<div className="state"><p>Carregando administração…</p></div>}>
                  <AdminView />
                </Suspense>
              )}
              <footer className="legal-footer">
                Conteúdo educacional gerado com apoio de IA. Não é recomendação de investimento nem relatório de analista (Resolução CVM 20/2021).
                A TraderIA não é corretora, não executa ordens e nunca pede dinheiro, Pix ou senhas de banco ou corretora.
                {" "}<button onClick={() => setLegal("termos")}>Termos de Uso</button>
                {" · "}<button onClick={() => setLegal("privacidade")}>Privacidade</button>
                {" · "}<button onClick={() => setLegal("riscos")}>Riscos</button>
                {" · "}<button onClick={() => setLegal("dados")}>Meus dados</button>
              </footer>
            </ErrorBoundary>
          </main>
        </div>
      </div>
      {legal && (
        <Suspense fallback={null}>
          <LegalModal key={legal} initial={legal} authed onClose={() => setLegal(null)} />
        </Suspense>
      )}
      </MotionConfig>
    </QueryClientProvider>
    </AcceptGate>
  );
}
