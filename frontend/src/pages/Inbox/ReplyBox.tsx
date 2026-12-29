import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import toast from 'react-hot-toast';
import axios from 'axios';
import type { TFunction } from 'i18next';
import { aiApi } from '@/services/ai';
import { messagesApi } from '@/services/messages';
import type { AiLanguage, ApiError } from '@/types';

// The reply box of an email conversation; WhatsApp is replied to in the workbench.
interface Props {
  contactId: string;
  aiEnabled: boolean;
  messageCount: number;
  onSent: () => void;
}

function aiErrorMessage(error: unknown, t: TFunction<'inbox'>) {
  if (!axios.isAxiosError<ApiError>(error) || !error.response) return t('aiTemporarilyUnavailable');
  switch (error.response.data?.error?.code) {
    case 'AI_UNAVAILABLE': return t('aiTemporarilyUnavailable');
    case 'AI_SERVICE_BLOCKED': return t('common:aiServiceBlocked');
    case 'AI_ERROR': return t('aiError');
    case 'AI_NOT_CONFIGURED': return t('aiNotEnabled');
    case 'NO_MESSAGES': return t('aiNoMessages');
    case 'NOT_ASSIGNED': return t('notAssigned');
    default: return t('aiRequestFailed');
  }
}

function defaultDraftLanguage(language: string): AiLanguage {
  return language.startsWith('en') ? 'en' : 'zh-CN';
}

export default function ReplyBox({ contactId, aiEnabled, messageCount, onSent }: Props) {
  const { t, i18n } = useTranslation('inbox');
  const [message, setMessage] = useState('');
  const [subject, setSubject] = useState('');
  const [instruction, setInstruction] = useState('');
  const [outputLanguage, setOutputLanguage] = useState<AiLanguage>(() => defaultDraftLanguage(i18n.language));
  const [translationLanguage, setTranslationLanguage] = useState<AiLanguage>('en');
  const [noteForAgent, setNoteForAgent] = useState('');
  const [sending, setSending] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [translating, setTranslating] = useState(false);
  const activeContactId = useRef(contactId);
  const previousContactId = useRef(contactId);
  const aiRequestVersion = useRef(0);
  if (previousContactId.current !== contactId) {
    previousContactId.current = contactId;
    aiRequestVersion.current += 1;
  }
  activeContactId.current = contactId;
  const normalizedMessage = message.trim();
  const translationInvalid = !normalizedMessage || Array.from(normalizedMessage).length > 2000;

  useEffect(() => {
    setMessage('');
    setSubject('');
    setInstruction('');
    setNoteForAgent('');
    setDrafting(false);
    setTranslating(false);
  }, [contactId]);

  const send = async (text: string) => {
    setSending(true);
    try {
      const response = await messagesApi.sendEmail(contactId, subject, text);
      setMessage('');
      setSubject('');
      if (response.status === 200 || response.status === 202) setNoteForAgent('');
      onSent();
    } catch (error: unknown) {
      const apiMessage = axios.isAxiosError<ApiError>(error) ? error.response?.data?.error?.message : undefined;
      toast.error(apiMessage || t('sendFailed'));
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!normalizedMessage || sending) return;
    await send(message);
  };

  const createDraft = async () => {
    if (drafting || messageCount === 0) return;
    if ((message.trim() || subject.trim()) && !window.confirm(t('aiOverwriteConfirm'))) return;
    const requestedContactId = contactId;
    const requestVersion = ++aiRequestVersion.current;
    setNoteForAgent('');
    setDrafting(true);
    try {
      const response = await aiApi.createReplyDraft(requestedContactId, 'email', instruction.trim() || undefined, outputLanguage);
      if (activeContactId.current !== requestedContactId || aiRequestVersion.current !== requestVersion) return;
      setMessage(response.data.data.draft);
      setSubject(response.data.data.subject || '');
      setNoteForAgent(response.data.data.note_for_agent);
    } catch (error: unknown) {
      if (activeContactId.current === requestedContactId && aiRequestVersion.current === requestVersion) toast.error(aiErrorMessage(error, t));
    } finally {
      if (activeContactId.current === requestedContactId && aiRequestVersion.current === requestVersion) setDrafting(false);
    }
  };

  const translateReply = async () => {
    if (translating || translationInvalid) return;
    if (!window.confirm(t('aiOverwriteConfirm'))) return;
    const requestedContactId = contactId;
    const requestVersion = ++aiRequestVersion.current;
    setTranslating(true);
    try {
      const response = await aiApi.translate(requestedContactId, normalizedMessage, translationLanguage);
      if (activeContactId.current !== requestedContactId || aiRequestVersion.current !== requestVersion) return;
      setMessage(response.data.data.translation);
    } catch (error: unknown) {
      if (activeContactId.current === requestedContactId && aiRequestVersion.current === requestVersion) toast.error(aiErrorMessage(error, t));
    } finally {
      if (activeContactId.current === requestedContactId && aiRequestVersion.current === requestVersion) setTranslating(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-2 border-t border-dark-border p-3">
      <input className="input text-sm" placeholder={t('subject')} value={subject} onChange={(event) => setSubject(event.target.value)} />
      {aiEnabled && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn-secondary text-xs" disabled={drafting || translating || messageCount === 0} onClick={createDraft}>{drafting ? t('aiDraftLoading') : t('aiDraft')}</button>
            <input className="input min-w-40 flex-1 text-xs" maxLength={200} disabled={drafting || translating} placeholder={t('aiDraftInstruction')} value={instruction} onChange={(event) => setInstruction(event.target.value)} />
            <select className="input w-auto text-xs" disabled={drafting || translating} value={outputLanguage} onChange={(event) => setOutputLanguage(event.target.value as AiLanguage)}>
              <option value="zh-CN">{t('aiLanguageZhCn')}</option><option value="en">{t('aiLanguageEn')}</option><option value="ms">{t('aiLanguageMs')}</option>
            </select>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn-secondary text-xs" disabled={drafting || translating || translationInvalid} onClick={translateReply}>{translating ? t('aiTranslationLoading') : t('aiTranslateReply')}</button>
            <select className="input w-auto text-xs" disabled={drafting || translating} value={translationLanguage} onChange={(event) => setTranslationLanguage(event.target.value as AiLanguage)}>
              <option value="zh-CN">{t('aiLanguageZhCn')}</option><option value="en">{t('aiLanguageEn')}</option><option value="ms">{t('aiLanguageMs')}</option>
            </select>
            {translationInvalid && <p className="text-xs text-text-muted">{!normalizedMessage ? t('aiTranslationEmpty') : t('aiTranslationInputTooLong')}</p>}
          </div>
          {noteForAgent && <p className="text-xs text-text-secondary">{t('aiGeneratedUnverified')} · {noteForAgent}</p>}
        </div>
      )}
      <div className="flex gap-2">
        <textarea className="input flex-1 resize-none text-sm" placeholder={t('replyPlaceholder')} value={message} rows={3} onChange={(event) => setMessage(event.target.value)} />
        <button type="submit" disabled={sending || !normalizedMessage} className="btn-primary px-4 text-sm">{t('send')}</button>
      </div>
    </form>
  );
}
