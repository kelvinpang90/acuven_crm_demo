import { useState, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';

interface SearchInputProps {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  maxLength?: number;
}

export default function SearchInput({ value, onChange, placeholder, maxLength }: SearchInputProps) {
  const { t } = useTranslation();
  const [local, setLocal] = useState(value);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  // The handler of the latest render, so a filter chosen while typing is not lost (docs/pipeline-filter.md 5.3).
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => { setLocal(value); }, [value]);

  // A search still waiting must not fire after the page has gone.
  useEffect(() => () => clearTimeout(timer.current), []);

  const handleChange = (v: string) => {
    setLocal(v);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => onChangeRef.current(v), 300);
  };

  return (
    <div className="relative">
      <svg className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-text-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
      </svg>
      <input
        type="text"
        className="input pl-9"
        placeholder={placeholder || t('search')}
        value={local}
        maxLength={maxLength}
        onChange={(e) => handleChange(e.target.value)}
      />
    </div>
  );
}
