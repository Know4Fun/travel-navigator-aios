import React from 'react';
import {
  Camera,
  Compass,
  Landmark,
  Map as MapIcon,
  Plus,
  Search,
  Sparkles,
  Trash2,
  Utensils,
} from 'lucide-react';
import { SessionSummary } from '../types/travel';

interface SidebarProps {
  collapsed: boolean;
  sessions: SessionSummary[];
  activeSessionId: string | null;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onNewChat: () => void;
  onSelectSession: (id: string) => void;
  onDeleteSession: (id: string) => void;
  onQuickTheme: (themePrompt: string) => void;
}

const TRAVEL_THEMES = [
  { label: '城市漫游', icon: Compass, prompt: '上海出发去杭州玩3天，预算3800元，喜欢安静湖畔徒步与咖啡小店，不吃辣' },
  { label: '自然摄影', icon: Camera, prompt: '我们两个人想去大理玩5天，预算每人5000元，特别喜欢自然风光和拍照，不想去人太多的地方' },
  { label: '历史古迹', icon: Landmark, prompt: '我们两个人想去大同和北京玩5天4晚，从上海出发，总预算7500元，喜欢历史古迹和拍照，不吃太辣' },
  { label: '地道美食', icon: Utensils, prompt: '去成都玩4天，2人预算5500元，重点探索地道美食与茶馆慢生活，兼顾温和口味菜品' },
  { label: '跨城连游', icon: MapIcon, prompt: '北京加西安5天4晚双城文化连游，2人预算7000元，高铁接驳顺路不走回头路' },
];

export const Sidebar: React.FC<SidebarProps> = ({
  collapsed,
  sessions,
  activeSessionId,
  searchQuery,
  onSearchChange,
  onNewChat,
  onSelectSession,
  onDeleteSession,
  onQuickTheme,
}) => {
  if (collapsed) return null;

  return (
    <aside className="w-[260px] shrink-0 bg-linen-100 border-r border-linen-200 flex flex-col h-full select-none">
      {/* Brand header (inspired by 识拣) */}
      <div className="px-4 pt-4 pb-3 flex items-center gap-2.5">
        <div className="w-8 h-8 rounded-xl bg-forest-700 text-white flex items-center justify-center shadow-sm">
          <Sparkles className="w-4 h-4" />
        </div>
        <div className="min-w-0">
          <div className="text-[14px] font-semibold text-stone-900 tracking-tight truncate">
            Travel Navigator
          </div>
          <div className="text-[11px] text-stone-500 truncate">
            AIOS 黑板多智能体 · 帮你规划
          </div>
        </div>
      </div>

      {/* Primary New Planning button */}
      <div className="px-3 pb-3">
        <button
          onClick={onNewChat}
          className="w-full flex items-center gap-2 px-3.5 py-2.5 rounded-xl bg-white hover:bg-stone-50 text-stone-800 text-[13px] font-medium border border-linen-200 shadow-sm transition-colors"
        >
          <Plus className="w-4 h-4 text-forest-700" />
          <span>新建旅行规划</span>
        </button>
      </div>

      {/* Quick Scenario Categories (inspired by 识拣) */}
      <div className="px-3 pb-2">
        <div className="px-2 pb-1.5 text-[11px] font-medium text-stone-400">
          探索主题场景
        </div>
        <div className="space-y-0.5">
          {TRAVEL_THEMES.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.label}
                onClick={() => onQuickTheme(item.prompt)}
                className="w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-[13px] text-stone-700 hover:bg-linen-200/60 transition-colors text-left"
              >
                <Icon className="w-3.5 h-3.5 text-forest-700 shrink-0" />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="mx-3 my-2 border-t border-linen-200" />

      {/* History search & list (inspired by Qwen Chat) */}
      <div className="px-3 pb-2">
        <div className="px-2 pb-1.5 text-[11px] font-medium text-stone-400">
          规划历史
        </div>
        <div className="relative">
          <Search className="w-3.5 h-3.5 text-stone-400 absolute left-2.5 top-2.5" />
          <input
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="检索目的地或攻略..."
            className="w-full pl-8 pr-2.5 py-1.5 text-[12px] bg-white/80 border border-linen-200 rounded-lg focus:outline-none focus:border-forest-700 text-stone-700 placeholder:text-stone-400"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-3 space-y-1">
        {sessions.length === 0 ? (
          <div className="px-2 py-4 text-[12px] text-stone-400">
            暂无历史行程，输入需求开始一次AIOS协作规划。
          </div>
        ) : (
          sessions.map((s) => {
            const active = s.id === activeSessionId;
            return (
              <div
                key={s.id}
                onClick={() => onSelectSession(s.id)}
                className={`group flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg cursor-pointer transition-colors ${
                  active
                    ? 'bg-forest-50 text-forest-800 border border-forest-100'
                    : 'text-stone-700 hover:bg-linen-200/60'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="text-[12.5px] font-medium truncate">{s.title}</div>
                  {s.destination && (
                    <div className="text-[11px] text-stone-400 truncate">{s.destination}</div>
                  )}
                </div>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteSession(s.id);
                  }}
                  title="删除记录"
                  className="opacity-0 group-hover:opacity-100 p-1 rounded hover:bg-stone-200/70 text-stone-400 hover:text-stone-700 transition-opacity"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            );
          })
        )}
      </div>

      {/* Bottom Trust & Grounding Badge (inspired by 识拣 bottom-left indicator) */}
      <div className="px-4 py-3 border-t border-linen-200 text-[11.5px] text-stone-600 flex items-center gap-2">
        <span className="w-2 h-2 rounded-full bg-emerald-600 shrink-0" />
        <span className="truncate">行程事实附带实时工具来源</span>
      </div>
    </aside>
  );
};
