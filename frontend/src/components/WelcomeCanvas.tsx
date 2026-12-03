import React, { useState } from 'react';
import {
  ArrowUp,
  Briefcase,
  Calendar,
  MapPin,
  Mic,
  MicOff,
  Plane,
  SlidersHorizontal,
  Type,
  Wallet,
  X,
} from 'lucide-react';
import { useSpeechInput } from '../hooks/useSpeechInput';
import { TravelRequestPayload, ExecutionMode } from '../types/travel';

interface WelcomeCanvasProps {
  executionMode: ExecutionMode;
  modelPreset: string;
  onSubmit: (payload: TravelRequestPayload) => void;
}

const EXAMPLE_PROMPTS = [
  '我们两个人想去大同和北京玩5天4晚，从上海出发，总预算7500元，喜欢历史古迹和拍照，不吃太辣',
  '下周带父母三人从上海出发去杭州玩3天，预算5000元，偏好西湖清静路线与正宗杭帮菜，节奏轻松',
  '两个人想去大理玩5天，预算每人5000元，喜欢自然风光和日出摄影，不想去人太多的地方',
  '4天成都休闲美食游，2人预算4800元，看大熊猫和博物馆，想尝地道小吃但要能点不辣菜品',
];

export const WelcomeCanvas: React.FC<WelcomeCanvasProps> = ({
  executionMode,
  modelPreset,
  onSubmit,
}) => {
  const [entryMode, setEntryMode] = useState<'text' | 'voice'>('text');
  const [prompt, setPrompt] = useState('');
  const [destination, setDestination] = useState('');
  const [days, setDays] = useState<string>('');
  const [budget, setBudget] = useState<string>('');
  const [preference, setPreference] = useState('');
  const [skillActive, setSkillActive] = useState(true);
  const [openFilter, setOpenFilter] = useState<'dest' | 'days' | 'budget' | 'pref' | null>(null);

  const { listening, statusMessage, toggleListening } = useSpeechInput((text) => {
    setPrompt(text);
  });

  const handleSend = () => {
    const trimmed = prompt.trim();
    if (!trimmed) return;
    onSubmit({
      prompt: trimmed,
      destination: destination.trim() || undefined,
      days: days ? Number(days) : undefined,
      budget_cny: budget ? Number(budget) : undefined,
      preferences: preference.trim() ? preference.split(/[、,，\s]+/).filter(Boolean) : [],
      execution_mode: executionMode,
      model_preset: modelPreset === 'default' ? undefined : modelPreset,
    });
  };

  return (
    <div className="flex-1 flex flex-col items-center justify-center px-6 py-10 overflow-y-auto">
      <div className="w-full max-w-2xl">
        {/* Hero heading (inspired by 识拣 & Qwen) */}
        <div className="text-center mb-7">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-forest-50 text-forest-700 text-[12px] font-medium border border-forest-100 mb-3">
            <span>AIOS 共享黑板</span>
            <span>·</span>
            <span>4 并发领域专家 + 神经符号求解</span>
          </div>
          <h1 className="text-[30px] font-semibold text-stone-900 tracking-tight">
            这次想去哪儿玩？
          </h1>
          <p className="text-[13.5px] text-stone-500 mt-1.5">
            不用先选复杂表单，说清目的地、天数与预算，由 AIOS 专家团并行检索并核验后为你交付
          </p>
        </div>

        {/* Voice / Text Entry Switch Card (inspired by 识拣) */}
        {entryMode === 'voice' ? (
          <div className="bg-white rounded-3xl border border-linen-200 shadow-sm p-7 text-center mb-5">
            <div className="w-12 h-12 rounded-2xl bg-forest-700 text-white flex items-center justify-center mx-auto mb-3 shadow-sm">
              {listening ? <Mic className="w-5 h-5 animate-pulse" /> : <Mic className="w-5 h-5" />}
            </div>
            <div className="text-[14px] text-stone-700 font-medium mb-4">
              {listening ? '正在聆听你的旅行想法，说完可点击停止并发送...' : '用一句话告诉我你的旅行需求'}
            </div>
            <div className="flex items-center justify-center gap-3 mb-3">
              <button
                onClick={toggleListening}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-forest-700 hover:bg-forest-800 text-white text-[13.5px] font-medium transition-colors shadow-sm"
              >
                {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
                <span>{listening ? '停止录音' : '开始说'}</span>
              </button>
              <button
                onClick={() => setEntryMode('text')}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-linen-50 hover:bg-linen-100 text-stone-700 text-[13.5px] border border-linen-200 transition-colors"
              >
                <Type className="w-4 h-4" />
                <span>改用文字</span>
              </button>
            </div>
            {prompt && (
              <div className="mt-4 p-3 rounded-xl bg-linen-50 border border-linen-200 text-left flex items-center justify-between gap-3">
                <span className="text-[13px] text-stone-800">{prompt}</span>
                <button
                  onClick={handleSend}
                  className="px-3 py-1.5 rounded-lg bg-forest-700 text-white text-[12px] shrink-0"
                >
                  生成攻略
                </button>
              </div>
            )}
            {statusMessage && (
              <div className="text-[12px] text-amber-700 mt-2">{statusMessage}</div>
            )}
          </div>
        ) : (
          /* Rounded Composer Card (fusing 问点点 + Qwen + 识拣) */
          <div className="bg-white rounded-3xl border border-linen-200 shadow-sm p-4 mb-5 focus-within:border-forest-700 transition-colors">
            <textarea
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              placeholder="描述您的旅游需求，比如：我们两个人想去大同和北京玩5天4晚，从上海出发，总预算7500元，喜欢历史古迹和拍照，不吃太辣..."
              className="w-full resize-none bg-transparent text-[14px] text-stone-800 placeholder:text-stone-400 focus:outline-none leading-relaxed px-1"
            />

            {/* Popover for structured filter pills */}
            {openFilter && (
              <div className="mt-2 p-2.5 rounded-xl bg-linen-50 border border-linen-200 flex flex-wrap items-center gap-2 text-[12px]">
                {openFilter === 'dest' && (
                  <>
                    <span className="text-stone-500">目的地：</span>
                    <input
                      value={destination}
                      onChange={(e) => setDestination(e.target.value)}
                      placeholder="例如 大同,北京"
                      className="px-2.5 py-1 rounded-lg bg-white border border-linen-200 focus:outline-none focus:border-forest-700"
                    />
                  </>
                )}
                {openFilter === 'days' && (
                  <>
                    <span className="text-stone-500">游玩天数：</span>
                    <input
                      type="number"
                      min={1}
                      max={14}
                      value={days}
                      onChange={(e) => setDays(e.target.value)}
                      placeholder="1-14"
                      className="w-24 px-2.5 py-1 rounded-lg bg-white border border-linen-200 focus:outline-none focus:border-forest-700"
                    />
                  </>
                )}
                {openFilter === 'budget' && (
                  <>
                    <span className="text-stone-500">总预算（元）：</span>
                    <input
                      type="number"
                      min={500}
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                      placeholder="例如 7500"
                      className="w-28 px-2.5 py-1 rounded-lg bg-white border border-linen-200 focus:outline-none focus:border-forest-700"
                    />
                  </>
                )}
                {openFilter === 'pref' && (
                  <>
                    <span className="text-stone-500">偏好/忌口：</span>
                    <input
                      value={preference}
                      onChange={(e) => setPreference(e.target.value)}
                      placeholder="例如 历史古迹、拍照、不辣"
                      className="w-56 px-2.5 py-1 rounded-lg bg-white border border-linen-200 focus:outline-none focus:border-forest-700"
                    />
                  </>
                )}
                <button
                  onClick={() => setOpenFilter(null)}
                  className="ml-auto text-stone-500 hover:text-stone-800 px-2"
                >
                  完成
                </button>
              </div>
            )}

            {/* Bottom action & filter pill strip (inspired by 问点点 & 识拣) */}
            <div className="mt-3 pt-2.5 border-t border-linen-100 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
                {skillActive && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-forest-50 text-forest-700 font-medium border border-forest-100">
                    <Plane className="w-3 h-3" />
                    <span>做旅游攻略</span>
                    <button onClick={() => setSkillActive(false)} className="hover:text-forest-900">
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                )}

                <button
                  onClick={() => setOpenFilter(openFilter === 'dest' ? null : 'dest')}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full border transition-colors ${
                    destination
                      ? 'bg-forest-50 border-forest-200 text-forest-800'
                      : 'bg-linen-50 border-linen-200 text-stone-600 hover:bg-linen-100'
                  }`}
                >
                  <MapPin className="w-3 h-3" />
                  <span>{destination || '地点'}</span>
                </button>

                <button
                  onClick={() => setOpenFilter(openFilter === 'days' ? null : 'days')}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full border transition-colors ${
                    days
                      ? 'bg-forest-50 border-forest-200 text-forest-800'
                      : 'bg-linen-50 border-linen-200 text-stone-600 hover:bg-linen-100'
                  }`}
                >
                  <Calendar className="w-3 h-3" />
                  <span>{days ? `${days}天` : '时间'}</span>
                </button>

                <button
                  onClick={() => setOpenFilter(openFilter === 'budget' ? null : 'budget')}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full border transition-colors ${
                    budget
                      ? 'bg-forest-50 border-forest-200 text-forest-800'
                      : 'bg-linen-50 border-linen-200 text-stone-600 hover:bg-linen-100'
                  }`}
                >
                  <Wallet className="w-3 h-3" />
                  <span>{budget ? `¥${budget}` : '预算'}</span>
                </button>

                <button
                  onClick={() => setOpenFilter(openFilter === 'pref' ? null : 'pref')}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full border transition-colors ${
                    preference
                      ? 'bg-forest-50 border-forest-200 text-forest-800'
                      : 'bg-linen-50 border-linen-200 text-stone-600 hover:bg-linen-100'
                  }`}
                >
                  <SlidersHorizontal className="w-3 h-3" />
                  <span>{preference || '偏好'}</span>
                </button>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={() => setEntryMode('voice')}
                  title="切换语音输入"
                  className="p-2 rounded-full border border-linen-200 bg-linen-50 hover:bg-linen-100 text-stone-600 transition-colors"
                >
                  <Mic className="w-4 h-4" />
                </button>
                <button
                  onClick={handleSend}
                  disabled={!prompt.trim()}
                  title="开始 AIOS 规划"
                  className="w-9 h-9 rounded-full bg-forest-700 hover:bg-forest-800 disabled:bg-stone-300 text-white flex items-center justify-center transition-colors shadow-sm"
                >
                  <ArrowUp className="w-4 h-4" />
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Quick Example Prompts (inspired by Qwen Chat) */}
        <div className="space-y-1.5">
          {EXAMPLE_PROMPTS.map((ex) => (
            <button
              key={ex}
              onClick={() => setPrompt(ex)}
              className="w-full flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl bg-white/75 hover:bg-white border border-transparent hover:border-linen-200 text-left text-[13px] text-stone-600 hover:text-stone-900 transition-all"
            >
              <Briefcase className="w-3.5 h-3.5 text-forest-700 shrink-0" />
              <span className="truncate">{ex}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};
