/**
 * 「我的成长」页面的 Mock 数据。
 *
 * 设计原则：
 * 1. 每张能力卡片都对应一件真实可追溯的行动或成果（见 sourceProject），
 *    不虚构无法对应的能力；
 * 2. 成果写事实、复盘写用户自己的观察，不做权威认证式断言；
 * 3. 部分卡片带有证明链接，部分没有，用于覆盖“暂无证明链接”的展示；
 * 4. 历史决定与能力卡片可互相关联，便于体现“来源项目可见”；
 * 5. 所有日期均为固定展示字符串，不依赖当前时间。
 *
 * 全部为演示数据（isMock 固定 true），不连接接口，不做持久化。
 */

import type { GrowthCard, HistoryDecision } from '../../types/growth'

export const mockGrowthCards: GrowthCard[] = [
  {
    id: 'card-1',
    name: '持续行动力',
    sourceProject: '完成 30 天英语听力打卡',
    completedAt: '11 月 30 日',
    achievement: '连续 30 天完成每日 20 分钟精听，只有一次顺延到第二天补上。',
    reflection:
      '把时间固定在晚饭后，比每天临时决定什么时候听更容易坚持。时长不是关键，固定节奏才是。',
    proofLink: 'https://example.com/listening-30d',
    isMock: true,
  },
  {
    id: 'card-2',
    name: '结构化表达',
    sourceProject: '完成课程项目第一次展示',
    completedAt: '11 月 27 日',
    achievement: '把方案压缩到 8 页并完整试讲两次，现场拿到了老师和同学的具体反馈。',
    reflection: '先定三张核心图再写文字，比反过来有效；下次可以更早开始试讲。',
    proofLink: null,
    isMock: true,
  },
  {
    id: 'card-3',
    name: '信息取舍',
    sourceProject: '放弃报名短期训练营',
    completedAt: '11 月 15 日',
    achievement: '对比三个训练营的课程、费用和周期后，明确判断当前缺的是方法而不是督促。',
    reflection: '放弃也是一次有效决定：把时间与预算留给更匹配的方向。',
    proofLink: null,
    isMock: true,
  },
  {
    id: 'card-4',
    name: '主动求助',
    sourceProject: '与导师的一次研究方向沟通',
    completedAt: '11 月 26 日',
    achievement: '带着三个具体问题完成沟通，确认了研究方向上的两个关键假设。',
    reflection: '把模糊的困惑写成具体问题，沟通效率明显更高。',
    proofLink: null,
    isMock: true,
  },
]

export const mockHistoryDecisions: HistoryDecision[] = [
  {
    id: 'decision-1',
    question: '要不要报名一个短期训练营来提升自己？',
    conclusion: '暂不报名，先验证自己缺的是方法还是外部督促。',
    decidedAt: '11 月 15 日',
    outcome: '用一个月自学并完成 30 天听力打卡，确认固定节奏比外部督促更有效。',
    relatedCardId: 'card-3',
    isMock: true,
  },
  {
    id: 'decision-2',
    question: '研究方向上的几个疑问，要不要继续自己猜？',
    conclusion: '不再凭猜测推进，先约导师把问题一次问清。',
    decidedAt: '11 月 23 日',
    outcome: '已发出邮件并约到沟通时间，把三个关键问题列成了清单。',
    relatedCardId: 'card-4',
    isMock: true,
  },
  {
    id: 'decision-3',
    question: '课程项目展示要堆满内容，还是只讲清楚三张核心图？',
    conclusion: '压缩到 8 页，围绕三张核心图讲清楚。',
    decidedAt: '11 月 24 日',
    outcome: null,
    relatedCardId: 'card-2',
    isMock: true,
  },
]
