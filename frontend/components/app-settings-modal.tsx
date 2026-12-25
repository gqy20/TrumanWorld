"use client";

import { useEffect, useState } from "react";

import { Modal } from "@/components/modal";
import {
  getAppSettingsResult,
  updateAppSettingsResult,
  type AppSettings,
} from "@/lib/api";

export function AppSettingsButton() {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        onClick={() => setIsOpen(true)}
        title="设置"
        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 transition-all hover:bg-slate-100 hover:text-slate-600 active:scale-95"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" className="h-4 w-4">
          <line x1="4" y1="21" x2="4" y2="14" />
          <line x1="4" y1="10" x2="4" y2="3" />
          <line x1="12" y1="21" x2="12" y2="12" />
          <line x1="12" y1="8" x2="12" y2="3" />
          <line x1="20" y1="21" x2="20" y2="16" />
          <line x1="20" y1="12" x2="20" y2="3" />
          <line x1="1" y1="14" x2="7" y2="14" />
          <line x1="9" y1="8" x2="15" y2="8" />
          <line x1="17" y1="16" x2="23" y2="16" />
        </svg>
      </button>
      <AppSettingsModal isOpen={isOpen} onClose={() => setIsOpen(false)} />
    </>
  );
}

const inputClass =
  "w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-ink shadow-xs outline-none transition focus:border-moss focus:ring-2 focus:ring-moss/20";

function AppSettingsModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setSavedMessage(null);
    setError(null);
    void (async () => {
      const result = await getAppSettingsResult();
      if (result.data) {
        setSettings(result.data);
      } else {
        setError("读取设置失败，请确认应用已启动。");
      }
    })();
  }, [isOpen]);

  if (!isOpen) return null;

  const update = (patch: Partial<AppSettings>) => {
    setSettings((prev) => (prev ? { ...prev, ...patch } : prev));
  };

  const handleSave = async () => {
    if (!settings) return;
    setSaving(true);
    setSavedMessage(null);
    setError(null);
    const result = await updateAppSettingsResult({
      llm_provider: settings.llm_provider,
      llm_api_key: settings.llm_api_key,
      llm_base_url: settings.llm_base_url,
      llm_model: settings.llm_model,
      scheduler_interval_seconds: settings.scheduler_interval_seconds,
    });
    setSaving(false);
    if (result.data) {
      setSavedMessage("已保存，重启应用后生效。");
    } else {
      setError(result.error === "network_error" ? "网络错误，保存失败。" : "保存失败，请重试。");
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="设置" variant="panel" showCloseButton>
      <div className="space-y-5 px-2 pb-2">
        {!settings ? (
          <p className="px-2 text-sm text-slate-500">{error ?? "正在加载设置…"}</p>
        ) : (
          <>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-500">AI 服务类型</label>
              <select
                value={settings.llm_provider}
                onChange={(event) => update({ llm_provider: event.target.value })}
                className={inputClass}
              >
                <option value="anthropic">Anthropic Claude（官方）</option>
                <option value="openai">OpenAI 兼容接口（DeepSeek / 百炼 / 方舟…）</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-500">API Key</label>
              <input
                type="password"
                value={settings.llm_api_key}
                onChange={(event) => update({ llm_api_key: event.target.value })}
                placeholder="sk-..."
                className={inputClass}
                autoComplete="off"
              />
              <p className="text-[11px] leading-4 text-slate-400">
                不填写也可试玩（居民使用内置逻辑）；填写后居民由 AI 驱动。
              </p>
            </div>

            {settings.llm_provider === "openai" ? (
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-500">接口地址 Base URL</label>
                <input
                  value={settings.llm_base_url}
                  onChange={(event) => update({ llm_base_url: event.target.value })}
                  placeholder="https://api.deepseek.com/v1"
                  className={inputClass}
                />
              </div>
            ) : null}

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-500">模型名称</label>
              <input
                value={settings.llm_model}
                onChange={(event) => update({ llm_model: event.target.value })}
                placeholder={settings.llm_provider === "anthropic" ? "claude-sonnet-4-5" : "deepseek-chat"}
                className={inputClass}
              />
              <p className="text-[11px] leading-4 text-slate-400">
                留空时 Anthropic 自动使用默认模型；OpenAI 兼容接口建议填写（如 deepseek-chat）。
              </p>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-500">
                世界推进间隔（秒，越小越快）
              </label>
              <input
                type="number"
                min={0.1}
                max={60}
                step={0.1}
                value={settings.scheduler_interval_seconds}
                onChange={(event) =>
                  update({ scheduler_interval_seconds: Number(event.target.value) || 1 })
                }
                className={inputClass}
              />
            </div>

            {savedMessage ? (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs leading-5 text-emerald-800">
                {savedMessage}
              </div>
            ) : null}
            {error ? (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800">
                {error}
              </div>
            ) : null}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm text-slate-600 transition hover:bg-slate-50"
              >
                关闭
              </button>
              <button
                type="button"
                onClick={() => void handleSave()}
                disabled={saving}
                className="rounded-xl bg-moss px-4 py-2 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-50"
              >
                {saving ? "保存中…" : "保存"}
              </button>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
