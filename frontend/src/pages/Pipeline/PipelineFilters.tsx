import { useTranslation } from 'react-i18next';
import SearchInput from '@/components/common/SearchInput';
import type { PipelineOwner } from '@/services/pipeline';

export const SEARCH_MAX = 100;
export const OWNER_MAX = 36;
export const SOURCES = ['banking', 'food', 'hotel', 'realestate', 'retail', 'saas'];
export const PRIORITIES = ['high', 'mid', 'low'];

// What the page filters on, read from the URL; '' is not chosen (docs/pipeline-filter.md 5.2).
export interface PipelineFilterValues {
  q: string;
  owner: string;
  source: string;
  priority: string;
}

export type PipelineSelectField = 'owner' | 'source' | 'priority';

interface Props {
  values: PipelineFilterValues;
  // Managers and admins only; unassigned deals are seen by admins only (docs/pipeline-filter.md 5.1).
  showOwner: boolean;
  showUnassigned: boolean;
  // null until the first load returns.
  owners: PipelineOwner[] | null;
  // Changes when the search box must take the URL's value again (docs/pipeline-filter.md 5.3).
  searchKey: number;
  onSearch: (q: string) => void;
  onSelect: (field: PipelineSelectField, value: string) => void;
}

const SELECT_BASE =
  'input min-h-[44px] md:min-h-[38px] md:w-[168px] md:flex-none truncate pl-2 pr-1 md:px-3 text-[13px] md:text-sm';
const SELECT_ON = 'border-primary text-primary bg-primary/10 [&_option]:text-text-primary [&_option]:bg-dark-card';

export default function PipelineFilters({
  values,
  showOwner,
  showUnassigned,
  owners,
  searchKey,
  onSearch,
  onSelect,
}: Props) {
  const { t } = useTranslation('common');

  const ownerKnown =
    values.owner === '' ||
    (values.owner === 'none' ? showUnassigned : !!owners?.some((o) => o.id === values.owner));

  const selectClass = (on: boolean) => `${SELECT_BASE} ${on ? SELECT_ON : ''}`;

  return (
    <div className={`grid ${showOwner ? 'grid-cols-3' : 'grid-cols-2'} gap-2 mb-4 md:flex md:flex-wrap`}>
      <div className="col-span-full md:flex-1 md:min-w-[200px] [&_input]:min-h-[44px] md:[&_input]:min-h-[38px]">
        <SearchInput
          key={searchKey}
          value={values.q}
          onChange={onSearch}
          placeholder={t('pipelineFilter.searchPlaceholder')}
          maxLength={SEARCH_MAX}
        />
      </div>

      {showOwner &&
        (owners ? (
          <select
            aria-label={t('pipelineFilter.owner')}
            className={selectClass(values.owner !== '')}
            value={values.owner}
            onChange={(e) => onSelect('owner', e.target.value)}
          >
            <option value="">{t('pipelineFilter.allOwners')}</option>
            {showUnassigned && <option value="none">{t('pipelineFilter.unassigned')}</option>}
            {owners.map((o) => (
              <option key={o.id} value={o.id}>
                {o.is_active ? o.name : t('pipelineFilter.inactiveOwner', { name: o.name })}
              </option>
            ))}
            {!ownerKnown && <option value={values.owner}>{t('pipelineFilter.otherOwner')}</option>}
          </select>
        ) : (
          <select aria-label={t('pipelineFilter.owner')} className={selectClass(false)} value="" disabled>
            <option value="">{t('pipelineFilter.owner')}</option>
          </select>
        ))}

      <select
        aria-label={t('source')}
        className={selectClass(values.source !== '')}
        value={values.source}
        onChange={(e) => onSelect('source', e.target.value)}
      >
        <option value="">{t('pipelineFilter.allSources')}</option>
        {SOURCES.map((s) => (
          <option key={s} value={s}>
            {t(`sourceLabels.${s}`)}
          </option>
        ))}
        <option value="none">{t('pipelineFilter.noSource')}</option>
      </select>

      <select
        aria-label={t('priority')}
        className={selectClass(values.priority !== '')}
        value={values.priority}
        onChange={(e) => onSelect('priority', e.target.value)}
      >
        <option value="">{t('pipelineFilter.allPriorities')}</option>
        {PRIORITIES.map((p) => (
          <option key={p} value={p}>
            {t(`priorityLabels.${p}`)}
          </option>
        ))}
      </select>
    </div>
  );
}
