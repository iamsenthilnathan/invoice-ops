import {
  Activity,
  FileText,
  Inbox,
  LayoutDashboard,
  PanelLeftClose,
  PanelLeftOpen,
  ShoppingCart,
  Upload,
} from 'lucide-react';

export type NavRoute = 'inbox' | 'invoices' | 'purchase-orders' | 'overview' | 'history';

interface SidebarProps {
  activeRoute: NavRoute;
  onSelectRoute: (route: NavRoute) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  needsReviewCount: number;
  rejectedCount: number;
  onUploadClick: () => void;
}

export function Sidebar({
  activeRoute,
  onSelectRoute,
  collapsed,
  onToggleCollapse,
  needsReviewCount,
  rejectedCount,
  onUploadClick,
}: SidebarProps) {
  const workspaceItems: { id: NavRoute; label: string; icon: typeof Inbox; badge?: number; badgeType?: string }[] = [
    { id: 'inbox', label: 'Decision inbox', icon: Inbox, badge: needsReviewCount > 0 ? needsReviewCount : undefined, badgeType: 'review' },
    { id: 'invoices', label: 'All invoices', icon: FileText },
    { id: 'purchase-orders', label: 'Purchase orders', icon: ShoppingCart },
  ];

  const monitoringItems: { id: NavRoute; label: string; icon: typeof LayoutDashboard; badge?: number }[] = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'history', label: 'Execution history', icon: Activity, badge: rejectedCount > 0 ? rejectedCount : undefined },
  ];

  return (
    <aside className={`sidebar ${collapsed ? 'collapsed' : ''}`} aria-label="Primary navigation">
      <div className="sidebar-header">
        {!collapsed && (
          <div className="brand">
            <div className="brand-mark" aria-hidden="true">
              IO
            </div>
            <span className="brand-name">Invoice Ops</span>
          </div>
        )}
        <button
          type="button"
          className="icon-btn"
          onClick={onToggleCollapse}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <PanelLeftOpen size={18} strokeWidth={1.65} /> : <PanelLeftClose size={18} strokeWidth={1.65} />}
        </button>
      </div>

      <button
        type="button"
        className="upload-cta"
        onClick={onUploadClick}
        title="Upload invoice PDF"
        aria-label="Upload invoice"
      >
        <Upload size={16} strokeWidth={1.85} />
        {!collapsed && <span>Upload invoice</span>}
      </button>

      <nav className="nav-section" aria-label="Workspace">
        {!collapsed && <div className="nav-section-label">Workspace</div>}
        {workspaceItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeRoute === item.id;
          return (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${isActive ? 'active' : ''}`}
              onClick={() => onSelectRoute(item.id)}
              title={collapsed ? item.label : undefined}
              aria-current={isActive ? 'page' : undefined}
            >
              <span className="nav-item-left">
                <Icon size={18} strokeWidth={1.65} />
                {!collapsed && <span>{item.label}</span>}
              </span>
              {!collapsed && item.badge !== undefined && (
                <span className={`nav-badge ${item.badgeType ?? ''}`}>{item.badge}</span>
              )}
            </button>
          );
        })}
      </nav>

      <nav className="nav-section" aria-label="Monitoring">
        {!collapsed && <div className="nav-section-label">Monitoring</div>}
        {monitoringItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeRoute === item.id;
          return (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${isActive ? 'active' : ''}`}
              onClick={() => onSelectRoute(item.id)}
              title={collapsed ? item.label : undefined}
              aria-current={isActive ? 'page' : undefined}
            >
              <span className="nav-item-left">
                <Icon size={18} strokeWidth={1.65} />
                {!collapsed && <span>{item.label}</span>}
              </span>
              {!collapsed && item.badge !== undefined && <span className="nav-badge">{item.badge}</span>}
            </button>
          );
        })}
      </nav>
    </aside>
  );
}
