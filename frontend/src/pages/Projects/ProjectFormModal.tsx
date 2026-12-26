import { useState, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { projectsApi, projectApiError } from '@/services/projects';
import { PROJECT_STEPS, TOTAL_STEPS, stepName } from './steps';
import type { Project, ProjectDealPrefill, ProjectInput } from '@/types';

// Sentinel select value that switches the manager field to free-text entry.
const ADD_NEW = '__add_new__';

// Column limits in the database (docs/won-deal-to-project.md 二、4.6).
const MAX_LEN = { customer_name: 200, address: 300, service_type: 100, project_manager: 100 };

// A project from a won deal starts at step 5 "confirmed" (Q2).
const FROM_DEAL_STEP = 5;

interface Props {
  project?: Project | null; // present = edit mode
  fromDeal?: { dealId: string; prefill: ProjectDealPrefill } | null; // present = create from a won deal
  managers: string[]; // existing manager names, for the picker
  onClose: () => void;
  onSaved: (project: Project) => void;
  // The deal already has a project (409); open that one instead.
  onExisting?: (projectId: string) => void;
}

export default function ProjectFormModal({ project, fromDeal, managers, onClose, onSaved, onExisting }: Props) {
  const { t } = useTranslation('projects');
  const isEdit = Boolean(project);
  const prefill = fromDeal?.prefill;

  const [form, setForm] = useState<ProjectInput>({
    customer_name: project?.customer_name ?? prefill?.customer_name ?? '',
    address: project?.address ?? prefill?.address ?? '',
    service_type: project?.service_type ?? prefill?.service_type ?? '',
    project_manager: project?.project_manager ?? '',
    current_step: project?.current_step ?? (prefill ? FROM_DEAL_STEP : 1),
  });
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Keep the project's own manager selectable even if it's missing from the list.
  const managerOptions = useMemo(() => {
    const set = new Set(managers.filter(Boolean));
    if (project?.project_manager) set.add(project.project_manager);
    return Array.from(set).sort();
  }, [managers, project]);

  // No existing managers to pick from -> go straight to free-text entry.
  const [addingNew, setAddingNew] = useState(managerOptions.length === 0);

  // Warranty (step 12) can only be entered via "advance" + the confirmation
  // form, never by editing current_step directly. Keep it selectable only if
  // the project is already there (so an existing warranty project's own value
  // stays valid), never as a new destination.
  const stepOptions = useMemo(
    () => PROJECT_STEPS.filter((s) => s.no < TOTAL_STEPS || s.no === project?.current_step),
    [project]
  );

  const set = <K extends keyof ProjectInput>(key: K, value: ProjectInput[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  // While saving, ×, the backdrop and Cancel do nothing: the project may
  // already be created by the time the request returns.
  const close = () => {
    if (!saving) onClose();
  };

  const saveErrorMessage = (err: unknown): string => {
    if (!fromDeal) return t('errors.save_failed');
    const { status, code } = projectApiError(err);
    if (code === 'DEAL_NOT_WON') return t('errors.deal_not_won');
    if (status === 404) return t('errors.deal_not_found');
    return t('errors.save_failed');
  };

  const handleSave = async () => {
    // Trim so stray whitespace can't fork a duplicate manager/customer.
    const payload: ProjectInput = {
      ...form,
      customer_name: form.customer_name.trim(),
      address: form.address.trim(),
      service_type: form.service_type.trim(),
      project_manager: form.project_manager.trim(),
    };
    if (!payload.customer_name) {
      setError(t('validation.customer_required'));
      return;
    }
    setError(null);
    setSaveError(null);
    setSaving(true);
    try {
      let saved: Project;
      if (isEdit && project) {
        saved = await projectsApi.updateProject(project.id, payload);
      } else if (fromDeal) {
        saved = await projectsApi.createProjectFromDeal(fromDeal.dealId, payload);
      } else {
        saved = await projectsApi.createProject(payload);
      }
      onSaved(saved);
    } catch (err) {
      const { status, fields } = projectApiError(err);
      const existingId = fields?.project_id;
      if (fromDeal && status === 409 && existingId && onExisting) {
        onExisting(existingId);
        return;
      }
      setSaveError(saveErrorMessage(err));
      setSaving(false);
    }
  };

  const inputCls =
    'w-full bg-dark-bg border border-dark-border rounded-lg px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-primary/60';

  return (
    <>
      <div className="fixed inset-0 bg-black/50 z-50" onClick={close} />
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4 pointer-events-none">
        <div className="bg-dark-card border border-dark-border rounded-xl w-full max-w-md max-h-[90vh] flex flex-col pointer-events-auto shadow-xl">
          <div className="flex items-center justify-between p-4 border-b border-dark-border shrink-0">
            <h2 className="text-base font-semibold text-text-primary">
              {isEdit ? t('edit_project') : t('new_project')}
            </h2>
            <button
              onClick={close}
              disabled={saving}
              className="p-1 rounded hover:bg-dark-hover text-text-muted hover:text-text-primary disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              aria-label={t('actions.close')}
            >
              <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
              </svg>
            </button>
          </div>

          <div className="p-4 space-y-4 overflow-y-auto min-h-0 flex-1">
            {prefill && (
              <div className="px-3 py-2.5 rounded-lg bg-primary/10 text-sm">
                <p className="font-semibold text-text-primary">
                  {prefill.deal_title
                    ? t('from_deal.source', { title: prefill.deal_title, customer: prefill.contact_name })
                    : t('from_deal.source_no_title', { customer: prefill.contact_name })}
                </p>
                <p className="text-xs text-text-secondary mt-0.5">{t('from_deal.visibility')}</p>
              </div>
            )}

            <div>
              <label className="block text-xs text-text-muted mb-1">
                {t('fields.customer')} <span className="text-status-lost">*</span>
              </label>
              <input
                type="text"
                value={form.customer_name}
                onChange={(e) => set('customer_name', e.target.value)}
                maxLength={MAX_LEN.customer_name}
                className={inputCls}
                autoFocus
              />
            </div>

            <div>
              <label className="block text-xs text-text-muted mb-1">{t('fields.address')}</label>
              <input
                type="text"
                value={form.address}
                onChange={(e) => set('address', e.target.value)}
                maxLength={MAX_LEN.address}
                className={inputCls}
              />
            </div>

            <div>
              <label className="block text-xs text-text-muted mb-1">{t('fields.service_type')}</label>
              <input
                type="text"
                value={form.service_type}
                onChange={(e) => set('service_type', e.target.value)}
                maxLength={MAX_LEN.service_type}
                className={inputCls}
              />
            </div>

            {/* Manager: pick an existing name, or switch to free-text to add one */}
            <div>
              <label className="block text-xs text-text-muted mb-1">{t('fields.manager')}</label>
              {addingNew ? (
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={form.project_manager}
                    onChange={(e) => set('project_manager', e.target.value)}
                    maxLength={MAX_LEN.project_manager}
                    className={inputCls}
                    placeholder={t('fields.manager_new_placeholder')}
                  />
                  {managerOptions.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setAddingNew(false);
                        set('project_manager', '');
                      }}
                      className="shrink-0 px-3 py-2 text-xs text-text-secondary border border-dark-border rounded-lg hover:bg-dark-hover transition-colors"
                    >
                      {t('fields.manager_pick_existing')}
                    </button>
                  )}
                </div>
              ) : (
                <select
                  value={form.project_manager}
                  onChange={(e) => {
                    if (e.target.value === ADD_NEW) {
                      setAddingNew(true);
                      set('project_manager', '');
                    } else {
                      set('project_manager', e.target.value);
                    }
                  }}
                  className={inputCls}
                >
                  <option value="">{t('fields.manager_placeholder')}</option>
                  {managerOptions.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                  <option value={ADD_NEW}>{t('fields.manager_add_new')}</option>
                </select>
              )}
            </div>

            <div>
              <label className="block text-xs text-text-muted mb-1">{t('fields.current_step')}</label>
              <select
                value={form.current_step}
                onChange={(e) => set('current_step', Number(e.target.value))}
                className={inputCls}
              >
                {stepOptions.map((s) => (
                  <option key={s.no} value={s.no}>
                    {s.no}. {stepName(s.no, t)}
                  </option>
                ))}
              </select>
            </div>

            {error && <p className="text-xs text-status-lost">{error}</p>}
          </div>

          {saveError && (
            <p
              role="alert"
              className="mx-4 mb-4 px-3 py-2.5 text-sm text-status-lost bg-status-lost-bg border border-status-lost/30 rounded-lg shrink-0"
            >
              {saveError}
            </p>
          )}

          <div className="flex justify-end gap-2 p-4 border-t border-dark-border shrink-0">
            <button
              onClick={close}
              disabled={saving}
              className="px-4 py-2 text-sm text-text-muted hover:text-text-primary disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {t('actions.cancel')}
            </button>
            <button
              onClick={handleSave}
              disabled={saving}
              className="px-4 py-2 text-sm bg-primary text-white rounded-lg hover:bg-primary/90 disabled:opacity-50 transition-colors"
            >
              {saving ? t('actions.saving') : t('actions.save')}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
