import { useState, useEffect, lazy, Suspense } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, AlertCircle, CalendarDays, ArrowLeft } from "lucide-react";
import { apiClient } from "../api/client";
import { motion, AnimatePresence } from "framer-motion";
import MarketCard, { MARKET_META, metaFor } from "./MarketCard";
import MarketsView from "./MarketsView";

const NewsModal = lazy(() => import("./NewsModal"));
const ScreenerModal = lazy(() => import("./ScreenerModal"));
const BestTipsModal = lazy(() => import("./BestTipsModal"));
const BacktestModal = lazy(() => import("./BacktestModal"));
const HistoryModal = lazy(() => import("./HistoryModal"));
const AICostPanel = lazy(() => import("./AICostPanel"));
const AIPerformanceModal = lazy(() => import("./AIPerformanceModal"));
const UserAIsModal = lazy(() => import("./UserAIsModal"));

const VERDICT = {
  otimista:   { label: "Otimista",   color: "var(--up)",   glow: "var(--up)" },
  pessimista: { label: "Pessimista", color: "var(--down)", glow: "var(--down)" },
  neutro:     { label: "Neutro",     color: "var(--fg)",   glow: "var(--accent)" },
};

// Número que sobe até o valor final (uma vez, ao abrir)
function CountUp({ value }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setShown(value); return; }
    let raf, t0;
    const tick = (t) => {
      t0 ??= t;
      const k = Math.min(1, (t - t0) / 700);
      setShown(Math.round(value * (1 - Math.pow(1 - k, 3))));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return shown;
}

function Consensus({ consensus }) {
  const verdict = VERDICT[consensus.sentimento_geral] || VERDICT.neutro;
  const ok = consensus.ias_disponiveis || [];
  const failed = consensus.ias_com_erro || [];
  const total = ok.length + failed.length;
  const confidence = Math.round(consensus.score_confianca ?? 0);

  return (
    <section className="hero" aria-labelledby="consenso">
      <div>
        <div className="hero-kicker" id="consenso">Consenso Multi-IA</div>
        <div className="hero-verdict" style={{ color: verdict.color }}>{verdict.label}</div>
        <p className="hero-summary">{consensus.resumo_executivo || "As IAs ainda não enviaram a análise de hoje."}</p>
      </div>

      <div className="hero-side">
        <div className="stat">
          <div className="stat-label">Confiança</div>
          <div className="stat-value num"><CountUp value={confidence} />%</div>
          <div className="meter" aria-hidden>
            <motion.span initial={{ width: 0 }} animate={{ width: `${Math.min(confidence, 100)}%` }}
              transition={{ duration: 0.8, ease: [0.2, 0.8, 0.2, 1] }} />
          </div>
        </div>
        <div className="stat">
          <div className="stat-label">
            {ok.length > 1 ? `${consensus.ia_agreement_pct}% de acordo entre as IAs` : "IAs que responderam"}
          </div>
          <div className="stat-value num">{ok.length} de {total}</div>
          <div className="ia-list">
            {ok.map(ia => <span key={ia} className="ia-chip ok"><i />{consensus.ias_nomes?.[ia] || ia}</span>)}
            {failed.map(ia => <span key={ia} className="ia-chip" title="Não respondeu nesta análise"><i />{consensus.ias_nomes?.[ia] || ia}</span>)}
          </div>
        </div>
      </div>
    </section>
  );
}

export default function Dashboard({
  panel = null, setPanel = () => {},
  view = "painel", setView = () => {},
  marketKey = null, setMarketKey = () => {},
}) {
  const queryClient = useQueryClient();
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => apiClient.get("/dashboard"),
    refetchInterval: 1000 * 60 * 5,
  });

  const [modal, setModal] = useState(null); // { kind: "news"|"screener", key }
  const [historicalData, setHistoricalData] = useState(null);
  const [historicalDate, setHistoricalDate] = useState(null);
  const close = () => setPanel(null);

  const activeData = historicalData || data;

  if (isLoading && !historicalData) return (
    <div className="state">
      <RefreshCw className="animate-spin" size={28} />
      <p>Sincronizando com mercados globais...</p>
    </div>
  );

  if (isError && !historicalData) return (
    <div className="state">
      <AlertCircle size={32} style={{ color: "var(--down)" }} />
      <h2>Sem conexão com o backend</h2>
      <p>{error.message}</p>
      <button className="btn-ghost" onClick={() => refetch()}>Tentar novamente</button>
    </div>
  );

  // A data da análise já aparece na barra superior; o aviso de "última análise
  // válida" foi retirado a pedido do usuário.
  const { market_data = {}, volatility, ai_analysis, mlops } = activeData;
  const consensus = ai_analysis?.consensus || {};
  const order = Object.keys(MARKET_META);
  const rank = k => (order.indexOf(k) + 1 || 99);
  const markets = Object.values(market_data).filter(m => m && m.indices)
    .sort((a, b) => rank(a.market_key) - rank(b.market_key));
  const modalMeta = modal ? metaFor(modal.key) : null;
  const simulated = Boolean(mlops?.synthetic_backfill?.enabled);
  // no modo histórico, Notícias e Screener mostram o que havia naquele dia
  const fromDay = (part) => (historicalData && modal ? (historicalData[part]?.[modal.key] ?? null) : undefined);

  return (
    <>
      {!historicalData && simulated && (
        <div className="notice" role="status">
          <CalendarDays size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div><strong>Análise simulada:</strong> a análise mais recente no banco é um dia simulado do banco reserva. Os números são sintéticos, servem para estudo e não são recomendação. A próxima análise real substitui esta.</div>
        </div>
      )}
      {historicalData && (
        <div className="notice" role="status">
          <CalendarDays size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Modo histórico:</strong> análise de {historicalDate}.
            {simulated && " Dia simulado do banco reserva: números sintéticos, só para estudo."}
          </div>
          <button className="btn-ghost notice-action" onClick={() => {
            setHistoricalData(null); setHistoricalDate(null);
            queryClient.invalidateQueries({ queryKey: ["dashboard"] });
          }}><ArrowLeft size={13} />Voltar para hoje</button>
        </div>
      )}

      <AnimatePresence mode="wait">
        <motion.div key={view} className="view"
          initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.24, ease: [0.2, 0.8, 0.2, 1] }}>

          {view === "painel" && (
            <>
              <Consensus consensus={consensus} />
              <section aria-labelledby="mercados-titulo">
                <div className="section-head">
                  <h2 className="section-title" id="mercados-titulo">Mercados</h2>
                  <p className="section-sub">Índice principal de cada bolsa. Clique num card para abrir o gráfico completo.</p>
                </div>
                <div className="grid-markets">
                  {markets.map((m, i) => (
                    <MarketCard key={m.market_key} index={i} market={m} volatility={volatility?.[m.market_key]}
                      onOpen={key => { setMarketKey(key); setView("mercados"); }} />
                  ))}
                </div>
              </section>
            </>
          )}

          {view === "mercados" && (
            <MarketsView markets={markets} volatility={volatility} consensus={consensus}
              marketKey={marketKey} onSelect={setMarketKey}
              onNews={key => setModal({ kind: "news", key })}
              onScreener={key => setModal({ kind: "screener", key })} />
          )}

          {view === "custos" && (
            mlops?.costs?.total_calls > 0
              ? <Suspense fallback={null}><AICostPanel mlops={mlops} /></Suspense>
              : <div className="state"><p>Esta análise não registrou custos de IA.</p></div>
          )}
        </motion.div>
      </AnimatePresence>

      <Suspense fallback={null}>
        {modal?.kind === "news" && (
          <NewsModal key={modal.key} market={modal.key} label={modalMeta.label} flag={modalMeta.flag}
            preload={fromDay("news")} dateLabel={historicalData ? historicalDate : null} onClose={() => setModal(null)} />
        )}
        {modal?.kind === "screener" && (
          <ScreenerModal key={modal.key} market={modal.key} label={modalMeta.label} flag={modalMeta.flag}
            preload={fromDay("screener")} dateLabel={historicalData ? historicalDate : null} onClose={() => setModal(null)} />
        )}
        {panel === "tips" && <BestTipsModal onClose={close} />}
        {panel === "backtest" && <BacktestModal onClose={close} />}
        {panel === "performance" && <AIPerformanceModal onClose={close} />}
        {panel === "myais" && <UserAIsModal onClose={close} />}
        {panel === "history" && (
          <HistoryModal onClose={close} onSelectDate={(report, date) => {
            setHistoricalData(report); setHistoricalDate(date); close();
          }} />
        )}
      </Suspense>
    </>
  );
}
