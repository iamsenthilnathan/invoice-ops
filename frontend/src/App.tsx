import { useCallback, useEffect, useState } from 'react';
import { AllInvoicesView, type SortKey } from './components/AllInvoicesView';
import { DecisionInbox, type InboxFilter } from './components/DecisionInbox';
import { DecisionWorkspace } from './components/DecisionWorkspace';
import { ExecutionHistoryView } from './components/ExecutionHistoryView';
import { LiveExecutionView } from './components/LiveExecutionView';
import { OverviewView } from './components/OverviewView';
import { PurchaseOrdersView } from './components/PurchaseOrdersView';
import { Sidebar, type NavRoute } from './components/Sidebar';
import { UploadDialog } from './components/UploadDialog';
import { api } from './services/api';
import type { DashboardSummary, RunDetail, RunSummary } from './types/api';

export default function App() {
  const [activeRoute, setActiveRoute] = useState<NavRoute>('inbox');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [inboxCollapsed, setInboxCollapsed] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [processingRunId, setProcessingRunId] = useState<number | null>(null);

  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [runDetailsById, setRunDetailsById] = useState<Record<number, RunDetail>>({});
  const [summary, setSummary] = useState<DashboardSummary | null>(null);

  // Persisted inbox state
  const [filter, setFilter] = useState<InboxFilter>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);

  // Persisted All Invoices filter/sort state
  const [allSearch, setAllSearch] = useState('');
  const [allStatus, setAllStatus] = useState('ALL');
  const [sortKey, setSortKey] = useState<SortKey>('created_at');
  const [sortAsc, setSortAsc] = useState(false);

  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    setListLoading(true);
    setListError(null);
    try {
      const [runsData, summaryData] = await Promise.all([
        api.listRuns(),
        api.getDashboardSummary(),
      ]);
      setRuns(runsData);
      setSummary(summaryData);

      // Honor ?run=<id> deep-link if present, else select first needs-review run
      const urlRunParam = new URLSearchParams(window.location.search).get('run');
      const deepLinkId = urlRunParam ? Number(urlRunParam) : NaN;
      setSelectedRunId((prev) => {
        if (!Number.isNaN(deepLinkId) && runsData.some((r) => r.id === deepLinkId)) {
          return deepLinkId;
        }
        if (prev !== null && runsData.some((r) => r.id === prev)) return prev;
        const firstReview = runsData.find((r) => r.status === 'NEEDS_REVIEW');
        return firstReview ? firstReview.id : runsData[0]?.id ?? null;
      });

      const topIds = runsData.slice(0, 25).map((r) => r.id);
      const detailResults = await Promise.allSettled(topIds.map((id) => api.getRun(id)));
      const map: Record<number, RunDetail> = {};
      for (const res of detailResults) {
        if (res.status === 'fulfilled') {
          map[res.value.id] = res.value;
        }
      }
      setRunDetailsById((prev) => ({ ...prev, ...map }));
    } catch (err) {
      setListError(err instanceof Error ? err.message : 'Unable to reach backend API.');
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  const loadSelectedDetail = useCallback(async (runId: number) => {
    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await api.getRun(runId);
      setRunDetailsById((prev) => ({ ...prev, [runId]: detail }));
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : 'Unable to load run detail.');
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedRunId === null) return;
    if (!runDetailsById[selectedRunId]) {
      loadSelectedDetail(selectedRunId);
    }
  }, [selectedRunId, runDetailsById, loadSelectedDetail]);

  const openRunInWorkspace = (runId: number) => {
    setProcessingRunId(null);
    setSelectedRunId(runId);
    setFilter('ALL');
    setActiveRoute('inbox');
    // Update URL query param cleanly for bookmarking/refresh
    const url = new URL(window.location.href);
    url.searchParams.set('run', String(runId));
    window.history.replaceState({}, '', url.toString());
  };

  const selectedRun = selectedRunId !== null ? runDetailsById[selectedRunId] ?? null : null;

  const needsReviewCount =
    summary?.needs_review_count ?? runs.filter((r) => r.status === 'NEEDS_REVIEW').length;
  const rejectedCount =
    summary?.rejected_count ?? runs.filter((r) => r.status === 'REJECTED').length;

  return (
    <div className="app-shell">
      <Sidebar
        activeRoute={activeRoute}
        onSelectRoute={(route) => {
          setProcessingRunId(null);
          setActiveRoute(route);
        }}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
        needsReviewCount={needsReviewCount}
        rejectedCount={rejectedCount}
        onUploadClick={() => setUploadOpen(true)}
      />

      <main className="main-content">
        {processingRunId !== null ? (
          <LiveExecutionView
            runId={processingRunId}
            onComplete={(completedRun) => {
              setRunDetailsById((prev) => ({ ...prev, [completedRun.id]: completedRun }));
              loadRuns();
              openRunInWorkspace(completedRun.id);
            }}
            onBack={() => {
              setProcessingRunId(null);
              loadRuns();
              setActiveRoute('inbox');
            }}
          />
        ) : activeRoute === 'inbox' ? (
          <>
            {!inboxCollapsed && (
              <DecisionInbox
                runs={runs}
                runDetailsById={runDetailsById}
                filter={filter}
                onFilterChange={setFilter}
                searchQuery={searchQuery}
                onSearchChange={setSearchQuery}
                selectedRunId={selectedRunId}
                onSelectRun={(id) => {
                  setSelectedRunId(id);
                  const url = new URL(window.location.href);
                  url.searchParams.set('run', String(id));
                  window.history.replaceState({}, '', url.toString());
                }}
                onCollapseInbox={() => setInboxCollapsed(true)}
                loading={listLoading}
                error={listError}
                onRetry={loadRuns}
              />
            )}
            <DecisionWorkspace
              run={selectedRun}
              loading={detailLoading}
              error={detailError}
              inboxCollapsed={inboxCollapsed}
              onExpandInbox={() => setInboxCollapsed(false)}
              onRetry={() => selectedRunId !== null && loadSelectedDetail(selectedRunId)}
            />
          </>
        ) : activeRoute === 'invoices' ? (
          <AllInvoicesView
            runs={runs}
            runDetailsById={runDetailsById}
            loading={listLoading}
            error={listError}
            searchQuery={allSearch}
            onSearchChange={setAllSearch}
            statusFilter={allStatus}
            onStatusFilterChange={setAllStatus}
            sortKey={sortKey}
            sortAsc={sortAsc}
            onSort={(key) => {
              if (sortKey === key) setSortAsc((a) => !a);
              else {
                setSortKey(key);
                setSortAsc(key === 'vendor_name');
              }
            }}
            onSelectRun={openRunInWorkspace}
            onRetry={loadRuns}
          />
        ) : activeRoute === 'purchase-orders' ? (
          <PurchaseOrdersView runs={runs} onSelectInvoice={openRunInWorkspace} />
        ) : activeRoute === 'overview' ? (
          <OverviewView
            summary={summary}
            runs={runs}
            loading={listLoading}
            error={listError}
            onNavigateInbox={(inboxFilter) => {
              setFilter(inboxFilter);
              setActiveRoute('inbox');
            }}
            onRetry={loadRuns}
          />
        ) : (
          <ExecutionHistoryView runs={runs} onOpenWorkspace={openRunInWorkspace} />
        )}
      </main>

      <UploadDialog
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploadAccepted={(runId) => {
          setUploadOpen(false);
          setProcessingRunId(runId);
          loadRuns();
        }}
      />
    </div>
  );
}
