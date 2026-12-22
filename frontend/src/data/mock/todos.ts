/**
 * 「我的行动」页面的 Mock 待办数据。
 *
 * 设计原则：
 * 1. 六条数据覆盖五种状态：进行中 2 条，待开始、已完成、已暂停、已放弃各 1 条；
 * 2. 进行中任务有阶段进度、进展记录、阻碍和下一步建议；
 * 3. 已完成任务有完成记录与简短复盘；
 * 4. 已暂停、已放弃任务说明原因，用中性表达，不写成失败；
 * 5. 待开始任务不虚构已经发生的进展；
 * 6. 所有日期均为固定展示字符串，不依赖当前时间。
 *
 * 全部为演示数据（isMock 固定 true），不连接接口，不做持久化。
 */

import type { TodoItem } from '../../types/todo'

export const mockTodos: TodoItem[] = [
  {
    id: 'todo-1',
    title: '完成实习申请材料',
    goal: '本月内投出第一份完整的实习申请，先拿到一次真实反馈。',
    nextAction: '对照岗位要求，重写简历里三段项目经历。',
    dueDate: '11 月 28 日',
    status: 'doing',
    stageGoal: {
      label: '申请材料',
      completed: 2,
      total: 4,
    },
    progress: [
      {
        id: 'todo-1-progress-1',
        date: '11 月 18 日',
        summary: '整理出目标岗位清单，排除了三个方向不匹配的机会。',
        obstacle: null,
        nextStep: '确认两个重点岗位的投递截止时间。',
      },
      {
        id: 'todo-1-progress-2',
        date: '11 月 21 日',
        summary: '完成简历初稿和作品集目录。',
        obstacle: '项目描述还比较笼统，看不出自己具体做了什么。',
        nextStep: '按“背景—动作—结果”重写三段项目经历。',
      },
    ],
    statusNote: null,
    completedAt: null,
    isMock: true,
  },
  {
    id: 'todo-2',
    title: '完成课程项目第一次展示',
    goal: '在小组里把方案讲清楚，拿到老师和同学的具体反馈。',
    nextAction: '把演示稿压缩到 8 页，并完整试讲一次。',
    dueDate: '11 月 27 日',
    status: 'doing',
    stageGoal: {
      label: '展示准备',
      completed: 3,
      total: 5,
    },
    progress: [
      {
        id: 'todo-2-progress-1',
        date: '11 月 19 日',
        summary: '确定展示结构和组内分工。',
        obstacle: null,
        nextStep: '补齐数据部分的图表。',
      },
      {
        id: 'todo-2-progress-2',
        date: '11 月 22 日',
        summary: '完成前 5 页初稿。',
        obstacle: '图表口径还没有统一，不同页面的数字对不上。',
        nextStep: '今天先定下三张核心图，再回头改文字。',
      },
    ],
    statusNote: null,
    completedAt: null,
    isMock: true,
  },
  {
    id: 'todo-3',
    title: '预约一次导师沟通',
    goal: '把研究方向上的疑问一次问清楚，避免继续凭猜测做决定。',
    nextAction: '列出三个最想确认的问题，发邮件约时间。',
    dueDate: '11 月 26 日',
    status: 'todo',
    stageGoal: null,
    progress: [],
    statusNote: null,
    completedAt: null,
    isMock: true,
  },
  {
    id: 'todo-4',
    title: '完成 30 天英语听力打卡',
    goal: '用一个月确认自己能否稳定坚持一件小事。',
    nextAction: '把每日听力时间固定到晚饭后，减少临时决定。',
    dueDate: null,
    status: 'done',
    stageGoal: {
      label: '听力打卡',
      completed: 30,
      total: 30,
    },
    progress: [
      {
        id: 'todo-4-progress-1',
        date: '11 月 1 日',
        summary: '完成第 1 次 20 分钟精听，并把材料固定为一档节目。',
        obstacle: null,
        nextStep: '先不追求听懂每个词，只记录能抓到的信息。',
      },
      {
        id: 'todo-4-progress-2',
        date: '11 月 30 日',
        summary: '完成第 30 次精听，打卡全部结束。',
        obstacle: '第三周有一次差点中断，后来补在第二天完成。',
        nextStep: '把时间固定下来比增加时长更有效，可以继续保持。',
      },
    ],
    statusNote:
      '完成复盘：前两周最难，固定在同一时间听最有效。比起一次听很久，每天 20 分钟更容易坚持。',
    completedAt: '2026-11-30T21:00:00+08:00',
    isMock: true,
  },
  {
    id: 'todo-5',
    title: '整理个人作品集',
    goal: '把零散作品整理成一份可以投递的版本。',
    nextAction: '先确定收录哪三件作品，再补一段说明。',
    dueDate: '12 月 10 日',
    status: 'paused',
    stageGoal: {
      label: '作品整理',
      completed: 1,
      total: 5,
    },
    progress: [
      {
        id: 'todo-5-progress-1',
        date: '11 月 12 日',
        summary: '从旧项目里挑出 6 件候选作品。',
        obstacle: '其中 3 件缺少过程记录，只剩最终效果。',
        nextStep: '先从材料最完整的一件开始写作品说明。',
      },
    ],
    statusNote: '暂停原因：这段时间课业比较集中，想在期末结束后再继续。已完成的进度会保留。',
    completedAt: null,
    isMock: true,
  },
  {
    id: 'todo-6',
    title: '报名短期训练营',
    goal: '验证自己是否真的需要一段系统训练。',
    nextAction: '把预算留给更需要的方向，暂不报名。',
    dueDate: null,
    status: 'dropped',
    stageGoal: null,
    progress: [
      {
        id: 'todo-6-progress-1',
        date: '11 月 15 日',
        summary: '对比了三个训练营的课程安排、费用和周期。',
        obstacle: null,
        nextStep: '先确认自己缺的是方法，还是有人督促。',
      },
    ],
    statusNote:
      '放弃原因：对比后发现课程内容与当前目标不匹配，决定把时间和预算留给更需要的方向。这是信息更充分后的选择，不是失败。',
    completedAt: null,
    isMock: true,
  },
]
