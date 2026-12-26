import { Routes, Route, NavLink, Navigate, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { usePermission } from '@/hooks/usePermission';
import { lazy, Suspense, useEffect, useRef } from 'react';

const RoutingPage = lazy(() => import('./Routing'));
const UsersPage = lazy(() => import('./Users'));
const TargetsPage = lazy(() => import('./Targets'));
const IntegrationsPage = lazy(() => import('./Integrations'));
const IndustriesPage = lazy(() => import('./Industries'));
const CompanyPage = lazy(() => import('./Company'));

const NAV_ITEMS = [
  { path: 'routing', labelKey: 'routing' },
  { path: 'users', labelKey: 'users' },
  { path: 'targets', labelKey: 'targets' },
  { path: 'integrations', labelKey: 'integrations' },
  { path: 'industries', labelKey: 'industries' },
  { path: 'company', labelKey: 'companyProfile' },
];

export default function SettingsPage() {
  const { t } = useTranslation('settings');
  const { canManageSettings } = usePermission();
  const { pathname } = useLocation();
  const navRef = useRef<HTMLElement>(null);

  // Below md the nav scrolls sideways; bring the current item into view. On
  // the desktop column nothing overflows, so this does nothing.
  useEffect(() => {
    const nav = navRef.current;
    const active = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!nav || !active) return;
    nav.scrollLeft = active.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2;
  }, [pathname]);

  if (!canManageSettings) {
    return <Navigate to="/dashboard" replace />;
  }

  return (
    <div>
      <h1 className="text-2xl font-bold text-text-primary mb-4">{t('title')}</h1>
      <div className="flex flex-col gap-4 md:flex-row md:gap-6">
        {/* Sidebar nav; a sideways strip above the content on phones */}
        <nav
          ref={navRef}
          className="relative flex gap-1 overflow-x-auto -mx-4 px-4 md:block md:mx-0 md:px-0 md:overflow-visible md:w-48 md:shrink-0 md:space-y-1"
        >
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) =>
                `flex items-center shrink-0 whitespace-nowrap min-h-[44px] md:block md:min-h-0 md:whitespace-normal px-3 py-2 rounded-lg text-sm transition-colors ${
                  isActive
                    ? 'bg-primary/10 text-primary font-medium'
                    : 'text-text-secondary hover:bg-dark-hover hover:text-text-primary'
                }`
              }
            >
              {t(item.labelKey)}
            </NavLink>
          ))}
        </nav>

        {/* Content */}
        <div className="flex-1 min-w-0">
          <Suspense fallback={<div className="animate-pulse h-32 bg-dark-card rounded-xl" />}>
            <Routes>
              <Route index element={<Navigate to="routing" replace />} />
              <Route path="routing" element={<RoutingPage />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="targets" element={<TargetsPage />} />
              <Route path="integrations" element={<IntegrationsPage />} />
              <Route path="industries" element={<IndustriesPage />} />
              <Route path="company" element={<CompanyPage />} />
            </Routes>
          </Suspense>
        </div>
      </div>
    </div>
  );
}
